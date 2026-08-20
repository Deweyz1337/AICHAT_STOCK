# R2 optimized retrieval foundation — 2026-07-23

## Status

`Implemented locally; development verified; serving disabled`

This slice establishes the application contracts required before a new
reranker bake-off. It does not promote an index, consume holdout, change
answer acceptance or connect R2 to Chat.

## Implemented contracts

### Query Policy v2

- Identity: `vn-financial-query-policy/v2`
- Input route is server-owned; the policy does not infer capabilities from
  free-form keywords.
- Vietnamese aliases are bounded to income statement, balance sheet and cash
  flow routes.
- Alternative statement titles are encoded as bounded independent query
  variants and merged by best channel score. They are not concatenated into
  one diluted embedding.
- Original and expanded queries are available to local evaluation, while
  production trace may persist policy metadata without raw query text.

### Candidate Union v1

- Identity: `hybrid-candidate-union/v1`
- Applies channel bounds before union.
- Deduplicates by `chunk_id`.
- Preserves lexical/vector rank, raw channel score, matched channels and
  deterministic weighted-RRF preliminary score.
- Rejects unbounded limits and invalid weight configurations.

### Financial rerank passage v1

- Identity: `financial-rerank-passage/v1`
- Stable header contains ticker, period, report type, consolidation scope,
  section and page.
- Content is bounded independently from the header.
- Truncation and source chunk/document provenance remain explicit.
- The passage builder does not generate claims or graph relations.

## Development verification

| Candidate | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Frozen hybrid baseline | 0.386076 | 0.693038 | 0.721519 | 0.521734 | 0.571779 |
| Historical Query Policy v1 aliases | 0.386076 | 0.724684 | 0.772152 | 0.533428 | 0.592603 |

- Query population: 316 development-only cases.
- Filter leakage: zero.
- Baseline metrics reproduce the pre-refactor report exactly.
- Query Policy v1 reproduced the prior alias experiment exactly before the
  v2 multi-query audit slice.
- `ai_knowledge` tests: 73/73 pass with `config.test_sqlite_settings`.

## Boundary with R3 and R4

- R2 owns bounded query expansion, passage retrieval, candidate ranking and
  cited document evidence.
- R3 owns entity resolution, relation evidence and bounded graph traversal.
- R4 owns asynchronous plans, curated skills, checkpoints and published deep
  research artifacts.
- Candidate union and reranking remain internal R2 workers; they are not
  agents and cannot broaden the capability route.

## Next slice

1. Retrieve FTS top-30 and BGE-M3 top-30 under Query Policy v2. **Done.**
2. Materialize a deduplicated local candidate/passage pack. **Done.**
3. Add an optional reranker port with a null implementation and pinned
   `BAAI/bge-reranker-v2-m3` evaluation adapter. **Done.**
4. Compare no-rerank, pure rerank and bounded fusion on development.
5. Measure Hit/MRR/nDCG, latency, throughput and peak RSS.
6. Keep holdout sealed until candidate limits, passage version, model revision
   and selection rule are frozen.

## Candidate pack and reranker smoke result

The development-only pack is
`simulated_hybrid_top30_route_alias_candidate_pack.json`. It contains 316
queries, FTS/BGE-M3 channel metadata, bounded passage text and provenance for
each candidate. Filter leakage is zero.

## Owner-audited reranker result

The corrected 28-case recall slice now has 100% candidate Hit@30. Full top-30
`BAAI/bge-reranker-v2-m3` evaluation raises Hit@10 from 0.464286 to 0.821429
and nDCG@10 from 0.257357 to 0.409896. However, CPU float32 execution requires
1,432.431 seconds for 840 pairs (0.586 pairs/second, 1,843.895 MB peak RSS),
or approximately 51.2 seconds per query before answer generation. This is
positive quality evidence but fails the interactive latency gate; architecture
and serving remain unchanged. See
[`R2_RERANKER_28_AUDIT_RESULT_20260723.md`](R2_RERANKER_28_AUDIT_RESULT_20260723.md).

## AILEGAL model-independent structure prior

The selected improvement is now `formal-statement-structure-prior/v1`, learned
from AILEGAL's explicit invalid-chunk filtering stage but adapted to financial
statement titles. It performs a stable promotion without deleting candidates
or invoking another model. On 316 development queries it raises Hit@10 from
0.819620 to 0.933544 and MRR@30 from 0.571048 to 0.732161. On the audited
28-case slice it raises Hit@10 from 0.464286 to 0.928571, exceeding the BGE
top-30 reranker result of 0.821429 while adding negligible inference cost.
Filter leakage remains zero. See
[`R2_AILEGAL_MODEL_INDEPENDENT_LEARNINGS_20260723.md`](R2_AILEGAL_MODEL_INDEPENDENT_LEARNINGS_20260723.md).

The pinned BGE reranker was smoke-tested on the first 32 development queries
and rerank-k=6 (192 pairs). This is an adapter/runtime check, not a model
selection result:

| Metric | Candidate union | BGE rerank-k=6 | Lift |
|---|---:|---:|---:|
| Hit@1 | 46.88% | 43.75% | -3.13 pp |
| Hit@5 | 78.13% | 78.13% | 0 |
| Hit@10 | 78.13% | 78.13% | 0 |
| MRR@10 | 60.16% | 60.42% | +0.26 pp |
| nDCG@10 | 64.74% | 65.03% | +0.29 pp |

Operationally, this CPU smoke measured 0.346 pairs/second and 1,821 MB peak
RSS. It is therefore not sufficient to select the reranker for serving. A
full development run would be too expensive under the current CPU budget and
must be scheduled explicitly or moved to a suitable worker. The safe R2
default remains Query Policy v1 plus deterministic hybrid retrieval with the
optional reranker disabled.
