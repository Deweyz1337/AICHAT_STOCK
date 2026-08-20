# R2 E2E 50 New Cases Design

## Goal

Run 50 genuinely new Vietnamese investor questions through the local Chat V2
HTTP/SSE surface and produce an auditable case-by-case report. The run must not
change production, VPS data, the embedding index, or the accepted 20-case
baseline.

## Considered approaches

1. **Only paraphrase the existing 20 cases.** Cheap and useful for language
   robustness, but weak evidence of corpus breadth.
2. **Use 50 entirely new tickers.** Strong breadth, but weak regression coverage
   for the difficult table archetypes already repaired.
3. **Balanced breadth plus regression (selected).** Use 30 questions on tickers
   absent from the current 20-case E2E and 20 new questions on existing tickers
   with a different table, operation, period, row, or ambiguity condition.

The selected approach maximizes new evidence while retaining deliberate stress
coverage of fixed assets, inventory, receivables, related parties, banking
risk, segment reporting, multi-period comparison, aggregation, and ambiguous
dash/duplicate-entity cases.

## Case contract

Each case must contain:

- stable case ID `fresh50-01` through `fresh50-50`;
- ticker, sector, table archetype and difficulty;
- Vietnamese investor question;
- expected answer state;
- expected operation where source review makes it unambiguous;
- whether the query is answerable;
- source-review note and expected table/row/column semantics.

No case may repeat an existing E2E question or differ only by cosmetic
paraphrase. Questions must remain within the audited 293-document corpus.

## Coverage

- 30 cases on tickers not present in the original 20-case run;
- 20 cases on existing tickers with a new semantic target;
- at least 35 answerable deterministic cases;
- at least 10 deliberate `clarify`, `review_required`, or `insufficient` cases;
- all major table archetypes represented;
- lookup, row/column lookup, matrix lookup, comparison, aggregation and table
  summary represented;
- easy, medium and hard questions represented.

The exact distribution may shift after source inspection, but the 30/20 split,
50 total and safety-case minimum remain fixed.

## Execution

Use the existing local R2 Chat V2 profile and isolated PostgreSQL database.
Every case executes:

1. capability bootstrap and CSRF binding;
2. `POST /api/v2/ai/chat/turns`;
3. SSE consumption until terminal event;
4. terminal turn retrieval;
5. evidence, typed-plan and execution metadata inspection;
6. cleanup of test conversations.

The run is invalid if cleanup fails, any transport request has an internal
error, or test data is written outside the isolated local database.

## Acceptance

Transport acceptance:

- admit HTTP 202;
- SSE HTTP 200;
- detail HTTP 200;
- terminal status `completed`;
- no internal errors.

Product acceptance:

- observed state equals the reviewed expected state;
- published numeric answers have at least one accepted claim;
- every published claim has source cell IDs and one execution trace;
- citation validation is true;
- no reference/code cell is published as a financial value;
- clarification and review-required cases do not silently become full answers;
- request-time model counters are reported.

An unexpected answer is not automatically labeled wrong or accepted. It is
reviewed against the exact source table and the golden expectation is corrected
only when the source proves the original expectation wrong.

## Report

Produce JSON and Markdown reports containing:

- question and complete answer;
- expected and observed state;
- transport and product result;
- admit, SSE, detail and total latency;
- operation and answer shape;
- selected table IDs, row paths and column paths;
- claim IDs, evidence refs and citation validation;
- LLM, embedding and reranker calls;
- reviewer decision and failure reason.

The summary includes pass rates, answer-state distribution, operation/table
coverage, latency mean/median/p95/max, claim count, model calls, and a categorized
list of failures. Raw output stays under `output/ai_chat_eval/` and is not
committed.

## Boundaries

- Local only; no push, deploy, GitHub Actions or VPS mutation.
- No tuning based on the 50-case result during the same run.
- If failures reveal a code defect, report and diagnose them separately before
  any fix/retest cycle.
