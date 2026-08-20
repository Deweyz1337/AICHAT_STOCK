# R2 BGE Reranker — 28-Case Audited Result

## Status

`Development evidence retained; not selected after structure-prior comparison`

This experiment reranks the corrected top-30 candidate pack for the 28 cases
previously classified as dense recall failures. The benchmark remains
simulation-only and non-promotable.

## Inputs

- Candidate policy: `vn-financial-query-policy/v2`
- Candidate union: `hybrid-candidate-union/v1`
- Embedding model: pinned `BAAI/bge-m3`
- Reranker: pinned `BAAI/bge-reranker-v2-m3`
- Device/dtype: CPU / float32
- Passage limit: 512 pair tokens
- Audited queries: 28
- Candidate pairs scored: 840
- Filter leakage: zero

## Quality result

| Configuration | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| No rerank | 0.178571 | 0.357143 | 0.464286 | 0.261253 | 0.257357 |
| BGE rerank top-6 | **0.250000** | 0.357143 | 0.464286 | 0.305896 | 0.272076 |
| BGE rerank top-10 | 0.214286 | 0.357143 | 0.464286 | 0.292942 | 0.263895 |
| BGE rerank top-20 | 0.142857 | **0.571429** | 0.785714 | 0.321627 | 0.349190 |
| BGE rerank top-30 | 0.178571 | **0.571429** | **0.821429** | **0.361735** | **0.409896** |

Top-30 reranking moves 16 queries upward and 5 downward relative to the
candidate order. It raises Hit@10 by 35.71 percentage points and nDCG@10 by
0.152539. This confirms that the remaining problem is predominantly ranking,
not candidate recall.

## Five cases still outside top-10

| Query | Candidate rank | Reranked rank |
|---|---:|---:|
| BMP 2024 balance sheet | 14 | 18 |
| CII 2025 balance sheet | 22 | 11 |
| DXS 2025 balance sheet | 12 | 12 |
| MSN 2025 balance sheet | 19 | 14 |
| REE 2025 balance sheet | 17 | 11 |

These cases require passage/ranking analysis. They do not justify another
embedding bake-off because formal evidence is already present in top-30.

## Runtime result

- Reranker load: 0.751 seconds
- Rerank time: 1,432.431 seconds
- Throughput: 0.586 pairs/second
- Peak RSS: 1,843.895 MB
- Effective synchronous cost: approximately 51.2 seconds/query for 30
  candidates, before answer generation.

The quality gain is material, but CPU float32 top-30 reranking is not suitable
for an interactive production request path on the current local/VPS class of
hardware.

The later model-independent `formal-statement-structure-prior/v1` result
achieves Hit@10 0.928571 on the same audited slice, versus 0.821429 for this
reranker, without model inference. The reranker therefore remains an
experimental reference and is not selected for the R2 architecture.

## Decision

1. Keep BGE reranker as positive quality evidence, not as the current
   production default.
2. Do not select top-6 merely because it is cheaper: it cannot promote
   evidence initially ranked 7-30 into top-10.
3. Do not run the 316-query full top-30 CPU bake-off yet. It would consume
   several hours while the deployment form is already operationally invalid.
4. Next evaluate one optimized serving form using the same corrected pack:
   ONNX/OpenVINO or quantized CPU execution, a smaller multilingual reranker,
   or a GPU/external rerank worker.
5. Freeze the 28-case audited slice as the regression set. Any optimized
   candidate must preserve Hit@10 >= 0.821429 and nDCG@10 >= 0.409896 while
   materially reducing latency.

## Reproducibility

- Result:
  `output/ai_knowledge_eval/vn100_blind_reviewer_assignments_20260722/simulated_hybrid_query_policy_v2_manual_audited_bge_reranker_28_k30.json`
- Candidate pack:
  `output/ai_knowledge_eval/vn100_blind_reviewer_assignments_20260722/simulated_hybrid_top30_query_policy_v2_manual_audited_candidate_pack.json`
- Manual audit:
  `output/ai_knowledge_eval/vn100_blind_reviewer_assignments_20260722/simulated_preview_hybrid_manual_recall_audit.json`
