# R2 — Model-Independent Learnings from AILEGAL

## Decision

`Adopt document-structure prior; keep model rerankers out of the current architecture`

The useful lesson from AILEGAL is not a specific embedding or reranker model.
It is the separation of retrieval into explicit, testable stages:

1. bounded query variants;
2. dense and lexical candidate channels;
3. deterministic fusion and deduplication;
4. document-structure validation;
5. citation/evidence validation;
6. optional expensive ranking only after the cheap stages are exhausted.

## Pattern comparison

| AILEGAL pattern | R2 status | Decision |
|---|---|---|
| Dense + BM25/lexical retrieval | Already applied | Keep PostgreSQL FTS + pgvector channels |
| Weighted RRF | Already applied | Keep deterministic candidate union |
| Multi-query retrieval | Applied as Query Policy v2 | Use bounded independent statement-title variants |
| Dedup by document/article identity | Partially applied | `chunk_id` dedup exists; document/page aggregation remains a later task |
| Filter invalid chunks before answer | Partially applied | Evidence gate exists; formal statement structure prior added now |
| Retrieval cache / resume | Already applied | Candidate packs and immutable index manifests provide reproducibility |
| Citation-only evaluation | Already applied | R2 evaluation remains independent from answer generation |
| Hard-negative mining | Not applied | Defer until judgment coverage is stable and training is authorized |
| LLM query decomposition | Not applied in R2 statement retrieval | Keep for complex R3/R4 questions; avoid for simple statement routes |
| Cross-encoder/LLM reranking | Experimented, not selected | CPU latency fails the interactive serving gate |

## Formal statement structure prior

Identity: `formal-statement-structure-prior/v1`

The policy inspects only the bounded beginning of each candidate and promotes
pages containing a formal route-specific statement title:

- balance sheet: `BẢNG CÂN ĐỐI KẾ TOÁN` or
  `BÁO CÁO TÌNH HÌNH TÀI CHÍNH`;
- income statement: `BÁO CÁO KẾT QUẢ HOẠT ĐỘNG` or
  `BÁO CÁO KẾT QUẢ KINH DOANH`;
- cash flow: `BÁO CÁO LƯU CHUYỂN TIỀN TỆ`.

It uses a stable partition:

- no candidate is deleted;
- ordering inside the formal and non-formal groups is preserved;
- financial-note routes are unchanged;
- no LLM, embedding or reranker inference is added.

This directly addresses the AILEGAL lesson represented by
`filter_valid_chunks`: domain structure should remove or demote structurally
weak evidence before expensive ranking.

## Controlled development result

| Scope | Configuration | Hit@1 | Hit@5 | Hit@10 | Recall@30 | MRR@30 |
|---|---|---:|---:|---:|---:|---:|
| 316 queries | Query Policy v2 | 0.405063 | 0.768987 | 0.819620 | 0.924051 | 0.571048 |
| 316 queries | + structure prior v1 | **0.604430** | **0.911392** | **0.933544** | **0.958861** | **0.732161** |
| Audited 28 | Query Policy v2 | 0.178571 | 0.357143 | 0.464286 | 1.000000 | 0.294394 |
| Audited 28 | + structure prior v1 | **0.678571** | **0.892857** | **0.928571** | 1.000000 | **0.791013** |

Filter leakage remains zero.

The structure prior exceeds the BGE top-30 reranker on the audited slice:

- structure prior Hit@10: `0.928571`;
- BGE reranker Hit@10: `0.821429`;
- structure prior adds negligible inference cost;
- BGE reranker consumed approximately `51.2 seconds/query` on CPU.

## What is deliberately not copied

- AILEGAL's legal-article regexes and law-document identity rules do not map to
  financial statements.
- LLM decomposition is unnecessary for deterministic single-statement
  questions and would increase cost and nondeterminism.
- Hard-negative training is premature while the benchmark is still receiving
  source-scope corrections.
- GPU-specific offload/OOM logic is not required in the current R2 serving
  boundary.

## Next model-independent improvements

1. Add document/page/table-group aggregation so multiple pages or child tables
   from the same evidence group do not crowd out company-level evidence.
2. Add route-specific negative signals for TOC, audit opinion, board report and
   financial notes, but keep them as demotions rather than hard deletion.
3. Re-audit the remaining 12/316 candidate misses before changing retrieval.
4. Only after judgment stabilization, mine hard negatives from confirmed
   retrieval confusions if a trainable ranker is explicitly authorized.

The financial-notes route now has a separate table-aware design and full-corpus
audit. It deliberately does not reuse the formal-statement title prior because
24,288 note tables require title/row/unit/continuation evidence at a finer
granularity. See
[`R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md`](R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md).
