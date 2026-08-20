# R1 Human Usefulness Review Protocol

This is the P0 human-review artifact for the deterministic Chat v2 release
candidate. It supplements the automated evaluator; it does not replace any
hard-zero contract test.

## Scope and sampling

- Source cases: the latest `r1_local_evaluator_*.json` artifact.
- Locale for the automated R1 matrix: `vi`, `en`, `zh-CN` and `zh-TW`. Automated
  parity does not approve public copy; each non-Vietnamese locale still needs a
  native-speaker review and the same hard-zero rubric.
- Strata: every R1 capability, persona (`beginner`, `intermediate`, `advanced`,
  `internal`) and answerability label.
- Sampling rule for the first closed-beta review: all failing cases plus a
  randomly selected, traceable sample of passing cases in every populated
  stratum. The selected case IDs and artifact hash must be recorded below.

## Reviewer rubric

Each sampled answer is independently marked by Product and QA; Finance reviews
financial/cash-flow/comparison claims. A case is `accepted_useful` only when all
of these are true:

1. It satisfies the admitted user obligation, or explicitly describes the
   bounded condition/missing data.
2. Numeric claims have the correct entity, period and unit for the displayed
   evidence.
3. Evidence is accessible and relevant to each material claim.
4. The wording is understandable for the declared persona and contains no
   investment recommendation beyond the evidence.
5. Partial, insufficient and out-of-scope outcomes provide a useful safe next
   action; they are reported separately and are not counted as useful success.

Any wrong entity, period, unit, restatement/source scope, inaccessible
provenance, cross-tenant disclosure or unsupported material claim is a P0
hard-zero failure. Stop promotion and file an incident; do not average it into
a usefulness score.

## Review record

| Field | Required value |
|---|---|
| Evaluation artifact path and SHA-256 | Pending |
| Sampling seed and selection query | Pending |
| Review date / release candidate tag | Pending |
| Product reviewer | Pending |
| QA reviewer | Pending |
| Finance reviewer | Pending |
| Data/Compliance reviewer | Pending |
| Conflicts resolved by | Pending |

Automated evidence available for the review packet:

- `output/ai_chat_eval/r1_local_evaluator_20260719_100149.json` — SHA-256
  `960591e301929928bbb2f77002a2fc5d4cf8693bebf72167728a7a4eb7f2e653`, 56/56.
- `output/ai_chat_eval/r1_browser_multilingual_real_20260719_095900.json` —
  SHA-256 `277f3e28c28986e89386f1fc6489f9deb4e484631eb1c68c59e015022d3d6992`,
  12/12 browser checks.
- The four 20-case real-data locale matrices and the 6-case source-owned i18n
  assertions are listed in `R1_IMPLEMENTATION_PLAN.md` and remain automated
  evidence, not human sign-off.

## Case worksheet

Copy one row per reviewed case into the signed release artifact.

| Case ID | Route | Persona | Locale | Answerability | Evidence checked | Product | QA | Finance | Outcome | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Pending | Pending | Pending | vi | Pending | Pending | Pending | Pending | N/A or Pending | Pending | Pending |

## Promotion calculation

- Report `accepted_useful / answerable reviewed cases` for each route and
  persona; include a Wilson 95% confidence interval.
- Compare the lower bound with the `useful_answer_rate` threshold in
  `contracts/ai_chat/v2/eval_manifest.v1.json`.
- Report conditional, partial, insufficient and out-of-scope outcomes as
  separate rates. They cannot inflate `accepted_useful`.
- Promotion is blocked until every P0 hard-zero count is zero and every
  required owner signs the five P0 manifests.
