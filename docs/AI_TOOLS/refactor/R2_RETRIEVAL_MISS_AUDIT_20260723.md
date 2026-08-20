# R2 development retrieval miss audit — 2026-07-23

## Status

`Root-cause triage complete; targeted development experiments required`

This audit uses only the 316 simulation-development queries. The 85 holdout
queries remain unopened. All findings are simulation-only and every individual
miss remains `review_required` until a reviewer confirms the source page and
taxonomy.

## Population

- Hybrid baseline Hit@10: 228/316 (72.15%)
- Hybrid baseline misses: 88
- Misses by query type:
  - Balance sheet: 43
  - Income statement: 23
  - Cash flow: 11
  - Financial notes: 11

## Primary taxonomy

| Taxonomy | Count | Meaning |
|---|---:|---|
| `fusion_ranking_failure` | 46 | A channel or fused rank 11–30 contains the relevant chunk, but final top-10 misses it |
| `candidate_pool_limit` | 14 | Dense relevant rank is 21–30, below the frozen channel limit 20 |
| `dense_recall_failure` | 28 | Relevant chunk is absent from both FTS and dense top-30 |

Within the 88 baseline misses:

- Hybrid retrieves 11 in top-20 and 39 in top-30.
- Dense retrieves 11 in top-20 and 31 in top-30.
- FTS retrieves 36 in top-20 and 38 in top-30.
- Sixty misses have a relevant signal in at least one channel top-30; 28 are
  true top-30 recall failures under the current query/document representation.

## Query-type diagnosis

Balance-sheet misses comprise 15 fusion failures, 11 candidate-pool failures
and 17 dense-recall failures. Cash-flow misses comprise one fusion failure, two
candidate-pool failures and eight dense-recall failures. Together, balance
sheet and cash flow account for 25 of the 28 true recall failures.

The dominant observable mismatch is route vocabulary. User questions use
`tình hình tài chính`, while many relevant source headings use `bảng cân đối kế
toán`. Cash-flow pages similarly vary among `dòng tiền`, `lưu chuyển tiền tệ`
and `lưu chuyển tiền`. Metadata filters already identify ticker, period, report
type and scope; the remaining retrieval query needs route-aware aliases rather
than more conversational boilerplate.

Relevant pages average roughly 2.4–2.8k characters across the three primary
taxonomies. Page length alone does not support a broad re-chunking decision at
this stage. Missing or weak statement-title context and repeated statement-like
pages are more plausible causes. The automatic duplicate-page flag is only a
review hint and must not change labels by itself.

## Candidate-pool experiment

Increasing hybrid channel limit from 20 to 30 (while retaining weighted RRF)
improves development Hit@10 from 72.15% to 75.00% and balance-sheet Hit@10 from
37.68% to 44.93%. This recovers nine additional top-10 queries but changes the
configuration and increases retrieval/reranking cost. It is an experiment, not
the frozen candidate.

## Route-aware alias experiment

The first targeted experiment appended only bounded formal statement-title
aliases to each query. Source chunks, the BGE-M3 index, weighted-RRF weights
and `channel_limit=20` were unchanged. It used the same 316 development
queries and did not load holdout data.

| Metric | Frozen hybrid | Route-aware aliases | Absolute lift |
|---|---:|---:|---:|
| Hit@1 | 38.61% | 38.61% | 0.00 pp |
| Hit@5 | 69.30% | 72.47% | +3.16 pp |
| Hit@10 | 72.15% | 77.22% | +5.06 pp |
| MRR@10 | 52.17% | 53.34% | +1.17 pp |
| nDCG@10 | 57.18% | 59.26% | +2.08 pp |

Hit@10 by query type:

- Balance sheet: 37.68% → 53.62% (+15.94 pp)
- Cash flow: 21.43% → 28.57% (+7.14 pp)
- Income statement: 88.50% → 90.50% (+2.00 pp)
- Financial notes: unchanged at 66.67%

This validates route-aware query normalization as the first R2
implementation candidate. It remains development-only, has not been
human-adjudicated, and has not been checked on holdout.

## Recommended next experiments

1. Promote route-aware aliases to a versioned retrieval policy after reviewing
   the development deltas, then re-run the frozen development report:
   - balance sheet: `tình hình tài chính OR bảng cân đối kế toán`;
   - cash flow: `dòng tiền OR lưu chuyển tiền OR lưu chuyển tiền tệ`;
   - income statement: retain `kết quả kinh doanh` plus the formal statement
     title when needed.
2. Build a top-30 union candidate pack for a reranker experiment. Reranking can
   potentially help the 60 channel-recoverable misses but cannot repair the 28
   top-30 recall failures.
3. For the remaining 28, test title-aware document embedding or section-aware
   chunk context before re-embedding the entire corpus. Use a small, version-
   pinned development slice first because full BGE reindexing costs about 19
   CPU-hours locally.
4. Reconfirm labels/page anchors for every proposed fix. Do not tune against
   holdout and do not promote simulation acceptance.

## Artifacts

- `simulated_preview_hybrid_miss_analysis.json`: source-backed 88-case worklist.
- `simulated_preview_hybrid_development_route_aliases.json`: route-aware alias
  development report.
- `simulated_preview_route_aliases_comparison.json`: integrity-checked
  comparison against FTS and dense reports.
- Top-30 FTS, dense and hybrid reports preserve ranks and scores for each case.
- The channel-limit-30 report is retained separately and must not overwrite the
  frozen channel-limit-20 baseline.
