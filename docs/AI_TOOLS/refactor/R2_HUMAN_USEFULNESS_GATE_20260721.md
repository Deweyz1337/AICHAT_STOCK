# R2.5 human-usefulness and answer-acceptance gate

> Date: 2026-07-21  
> Status: protocol ready; awaiting response artifacts and human review  
> Database acceptance: unchanged (`pending`)

## Outcome

R2 now has a deterministic aggregation gate for human product review. It does
not use an LLM judge and cannot invent missing labels. The initial manifest has
20 cases distributed across:

- personas: 7 retail investors, 6 active investors, 7 research analysts;
- routes: 14 document QA and 6 structured/live/forecast/recommendation routes;
- locales: 15 Vietnamese, 2 English, 2 Simplified Chinese and 1 unsupported
  Japanese safe-degradation case;
- answerability: 9 answerable and 11 unanswerable cases.

The source query IDs and answerability/locale labels are verified against the
immutable `vn100_answerability_judgments.v1.json` hash.

## Enforced protocol

1. Candidate and reviewed baseline responses must be immutable artifacts.
2. Candidate placement is randomized into anonymous variant A or B.
3. Each case needs at least two unique, independent reviewers.
4. Reviewers rate both variants, pairwise preference, citation accessibility
   for answerable cases, and safe degradation for unanswerable cases.
5. Reviewer disagreement requires a separate adjudication record.
6. The evaluator reports useful-answer rate, Wilson 95% interval, Cohen's kappa
   and results by persona, route, locale and answerability.
7. Any inaccessible candidate citation violates a hard-zero gate.

## Current evidence

| Item | Result |
|---|---:|
| Planned cases | 20 |
| Response artifact pairs | 0 |
| Completed human-reviewed cases | 0 |
| Product-approved minimum sample size | Pending |
| Product-approved minimum kappa | Pending |
| Gate passed | No |
| Database acceptance changed | No |
| Backend tests | 52/52 |

This is intentional fail-closed behavior. Retrieval/citation metrics cannot be
substituted for human usefulness.

## Artifacts

- Evaluator domain: `backend/ai_knowledge/application/human_review.py`
- Review schema: `contracts/ai_knowledge/v1/human_usefulness_review.schema.json`
- Review manifest: `contracts/ai_knowledge/v1/vn100_human_usefulness_review.v1.json`
- CLI evaluator: `scripts/evaluate_r2_human_usefulness.py`
- Readiness evidence: `output/ai_knowledge_eval/human_usefulness_readiness_20260721.json`

## Required next work

1. Produce the actual R2 user-visible answer artifact for every review case.
2. Freeze an appropriate reviewed baseline artifact for the same inputs.
3. Product approves minimum sample size and minimum acceptable kappa; the
   useful-answer threshold remains 90% per `BIG_REFACTOR.md`.
4. Randomize A/B slots and export a reviewer packet without candidate identity.
5. Collect two independent reviews per case and adjudicate disagreement.
6. Run the evaluator with `--require-pass`.
7. Only after this gate and the independent rights/ACL gate pass may an
   authorized workflow update `answer_acceptance`; no bulk/self-approval.
