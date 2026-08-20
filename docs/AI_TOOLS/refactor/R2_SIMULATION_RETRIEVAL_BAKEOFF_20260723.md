# R2 simulation retrieval bake-off — 2026-07-23

## Status

`Development diagnostic passed; human benchmark acceptance pending`

This bake-off uses the 401-query simulation preview derived from two simulated
review personas and simulated adjudication. Only the 316 development queries
were executed. The 85 holdout queries remain unopened. Results are useful for
engineering diagnosis but are not eligible for production model selection or
retrieval acceptance.

## Index integrity

- Index: `vn100-bge-m3-20260722-simulation-eval-v1`
- Status: `staged`
- Expected/actual embeddings: 20,099 / 20,099
- Source versions: 279
- Missing manifest versions: 0
- Embedding/content hash failures: 0
- Filter leakage in all evaluations: 0

## Development results

| Retriever | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| PostgreSQL FTS | 0.0601 | 0.2120 | 0.6139 | 0.1575 | 0.2592 |
| BGE-M3 dense | 0.1994 | 0.5285 | 0.6551 | 0.3410 | 0.4161 |
| Hybrid weighted RRF | **0.3861** | **0.6930** | **0.7215** | **0.5217** | **0.5718** |

Hybrid configuration: lexical weight 0.5, vector weight 1.0, RRF `k=60`,
channel limit 20 and final limit 10.

Absolute hybrid lift over FTS is +0.3259 Hit@1, +0.4810 Hit@5, +0.1076
Hit@10, +0.3642 MRR@10 and +0.3126 nDCG@10. Dense retrieval also improves
every primary metric over FTS, but hybrid produces the strongest development
result.

## Query-type findings

Hybrid Hit@10 by query type:

- Income statement: 0.8850 (177/200 hit; 23 miss)
- Financial notes: 0.6667 (22/33 hit; 11 miss)
- Balance sheet: 0.3768 (26/69 hit; 43 miss)
- Cash flow: 0.2143 (3/14 hit; 11 miss)

Balance-sheet and cash-flow page discrimination are the primary retrieval gaps.
Do not tune RRF weights blindly: inspect development misses for repeated page
headings, page-level chunk size, statement-title coverage and relevant-page
label quality first.

## Decision boundary

The current engineering candidate is weighted-RRF hybrid, not dense-only or
FTS-only. This is a simulation finding, not a frozen architecture decision.
Before holdout:

1. Complete real independent review and adjudication of the benchmark.
2. Audit the 88 hybrid development misses, especially 54 balance-sheet/cash-
   flow misses.
3. Decide whether the fix belongs to labels, chunking, query normalization or
   retrieval configuration.
4. Freeze model revision, query/document preprocessing, RRF weights, channel
   limit and final top-k.
5. Run the holdout exactly once against the frozen accepted benchmark.

No index was activated for Chat and no retrieval/answer acceptance state was
promoted by this bake-off.

The subsequent source-backed miss audit classifies all 88 development misses:
46 fusion ranking failures, 14 candidate-pool-limit failures and 28 true top-30
recall failures. See
[`R2_RETRIEVAL_MISS_AUDIT_20260723.md`](R2_RETRIEVAL_MISS_AUDIT_20260723.md).
