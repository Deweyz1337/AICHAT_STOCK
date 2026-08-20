# R2 simulated product-user review — 2026-07-22

## Status

`Needs independent human confirmation`

This exercise completed Reviewer A as a product-user proxy. It is explicitly
recorded as `simulated_user_ai_assisted`; it is useful for UAT and corpus QA but
does not count as an independent human review and cannot promote retrieval or
answer acceptance.

## Scope and outcome

- Reviewed candidates: 582
- Proposed rewrites confirmed by the simulation: 430
- Proposed rejects confirmed by the simulation: 152
- Reviewer A completion: 582/582
- Reviewer B conservative simulation: 582/582
- Agreement: 531
- Disagreement: 51
- Simulated adjudication: 51/51
- Integrity failures: 0
- Acceptance promoted: no

The initial Reviewer A rewrite population contains 93 balance-sheet, 16 cash-flow, 254
income-statement and 67 material financial-note queries. Rejections cover 17
table-of-contents candidates, 128 generic company/notes pages, two
non-financial disclosure pages and five duplicate benchmark queries, with the
remaining cases rejected for low retrieval value.

Reviewer B used blind packets and source Markdown only, did not read the AI
proposal, and applied a more conservative materiality policy. It produced 389
rewrites and 193 rejects. The two simulations agreed on 531 rows and disagreed
on 51. Simulated adjudication retained 17 entity-structure questions and
rejected 34 generic-profile, duplicate or source-conflicted questions.

The resulting non-promotable benchmark preview contains 401 eligible queries:
316 development and 85 holdout. It rejects 181 original candidates. The preview
is suitable for checking evaluator/index plumbing only; it is not valid evidence
for model selection or release acceptance.

## Evaluator plumbing result

The legacy evaluator assumed one document per ticker through
`documents[ticker]`, which is invalid for a full corpus containing 2024, 2025
and Q1-2026 versions of the same company. It now supports version-scoped preview
rows (`document_version_id + filters`) while retaining the legacy pilot schema.
Simulation input requires the explicit `--allow-simulation-preview` flag and
the report marks its metrics as forbidden for model selection.

A first development-only FTS plumbing run covered all 316 preview development
queries with zero dataset errors and zero filter leakage. It returned zero
results because the full-corpus staging versions and chunks remain deliberately
inactive/non-searchable. This confirmed the gate behavior without changing the
source staging database.

## Isolated evaluation corpus and BGE build

An isolated local database named `tradingweb_knowledge_simulation_eval` was
created and migrated. It contains all 293 current document versions and 21,220
chunks. Only the 279 versions referenced by the 401 simulation-preview
judgments were enabled for retrieval in this database, producing 20,099
searchable chunks. Answer acceptance remains pending and the source staging
database was not changed.

Deterministic query normalization removes ticker, date and conversational
boilerplate already enforced by metadata filters. The 316-query development
FTS baseline then produced Hit@1 0.0601, Hit@5 0.2120, Hit@10 0.6139, MRR@10
0.1575 and nDCG@10 0.2592 with zero filter leakage. These are simulation-only
diagnostics, not release metrics.

The full BGE-M3 evaluation index uses the pinned manifest and local offline
cache. The builder now checkpoints vectors in batches and resumes an incomplete
`building`/`failed` generation; partial rows remain invisible to vector search
until the exact expected count is reached and the index becomes `staged`.
At the initial recording, index `vn100-bge-m3-20260722-simulation-eval-v1` was
building and was not eligible for evaluation or activation.

**Update 2026-07-23:** the index reached `staged` with 20,099/20,099 vectors,
zero manifest/hash failures and zero filter leakage. Development-only dense and
weighted-RRF hybrid evaluation is complete. Hybrid leads FTS and dense on all
primary metrics, reaching Hit@10 0.7215 and MRR@10 0.5217. The 85-query holdout
remains unopened. See
[`R2_SIMULATION_RETRIEVAL_BAKEOFF_20260723.md`](R2_SIMULATION_RETRIEVAL_BAKEOFF_20260723.md).

## Material finding repaired during review

The first simulation exposed an over-broad heading cleanup expression that
removed the first letter from legitimate Vietnamese words, including `cấu
trúc` and `danh sách`. The rule was narrowed to remove only explicit list
markers such as `(d)`, `d.`, or numeric prefixes. The curation draft, both blind
assignments, handoff manifest and simulated Reviewer A output were regenerated
from the clean source. The final scan found zero known missing-prefix cases and
all page/provenance validators passed.

## Remaining gate

1. Two real reviewers must independently confirm or replace the two simulated
   sets.
2. A real adjudicator must resolve disagreements without seeing the simulated
   adjudication as authoritative evidence.
3. Run the independent-review evaluator.
4. Send disagreements to an independent adjudicator.
5. Freeze the accepted development/holdout benchmark before BGE-M3 bake-off.

Do not use the simulated review as human evidence and do not tune against the
hidden holdout tickers.
