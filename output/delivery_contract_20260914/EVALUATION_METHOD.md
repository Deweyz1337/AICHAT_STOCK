# Delivery evidence inventory and denominator rules

Date: 2026-09-14
Status: read-only inventory while the product remains unfrozen. The candidate
runtime observations below are diagnostic evidence, not a final release claim.
The withheld catalog has not been run or exposed for tuning.

## Gold and identity rules

The frozen fixture is derived from the original questions, the two recorded
Q207 plans, and accepted source receipts. Its normalizer and renderer fields
are observations, not gold (`normalizer_is_gold=false`, `renderer_is_gold=false`).

Historical grading requires both the exact question and the recorded turn ID.
Fresh grading uses the catalog ID, byte-for-byte question text, and the exact
`known_as_of` value (including `null`). A new turn ID is evidence only. The same
question with a different publication cutoff is a different experimental input
and is not comparable. A source-unavailable answer and a missing published
answer are reported separately from a graded content or contract failure.

Only rows with accepted source evidence, reviewed fixture gold, and a
comparable saved request can enter a numerical denominator. Semantic-review
rows remain visible but have `passed=null` and contribute no numerical metric.

## Evidence inventory

| Evidence set | Saved evidence | Observed condition | Permitted use | Denominator treatment |
|---|---|---|---|---|
| Historical replay / before snapshot | `evaluation/before/acceptance_audit.json`; `before/`; original `release_additional_live/Q207.json`, `traces_release/731d7ded-5459-4a4b-83e2-191484569c4e.jsonl`, and `release_explanation_live/Q203.json` | Exactly three real turns: Q207 API plan-a, Q207 UI/history plan-b, and Q203 API. Q207 plan-a is `full` but misses the formula; plan-b is `partial` and misses the formula; Q203 is `insufficient` with the original duplicate/gap failures. | Frozen first-red baseline and historical cause evidence. | Base report only: 3 graded turns; required components `10/14`, false-full `1/3`. This is not a current product score and does not grade unrun variants. |
| Sandbox live catalog (10) | `live/manifest.json`, `live/summary.json`, `live_runner.log`, `live/Q*.json` | `known_as_of=2026-09-14`; 9 completed and 1 failed; 9 planner request errors. Q301/Q302/Q307 have published limitations with unavailable source evidence; Q305 has no published answer. | Records the constrained-network execution/fallback behavior. | Four not gradable and six semantic review; numerical denominator `0`. The three source-unavailable rows are not content failures. |
| Network probe with cutoff | `network_probe/manifest.json`, `network_probe/Q301.json`, `network_probe/summary.json`, `network_probe.log` | One Q301 with `known_as_of=2026-09-14`; provider attempt returned HTTP 200, but the answer remained insufficient with no eligible source coverage. | Cutoff/source-availability behavior only. | Separate one-case probe; never merged with historical Q207 or the no-cutoff run. |
| No-cutoff candidate (10) | `live_no_cutoff_candidate/manifest.json`, `summary.json`, `live_no_cutoff_candidate.log`, and `evaluation/live_no_cutoff_candidate/acceptance_live.json` | `known_as_of=null`; 9 completed and 1 failed. Q321/Q322/Q327 are numerical candidates; Q323/Q324/Q326/Q328/Q331/Q332 are semantic review; Q325 has no published answer. | Candidate diagnostic evidence after the no-cutoff reproduction. | Numerical denominator `3`; semantic review `6`; not gradable `1`. Evidence class is `candidate_runtime_snapshot`, not final release evidence. |
| UI Q207 | `traces_verified/1e0b25aa-9363-40ef-87b5-fb41c353d722.jsonl` (direct UI publish) and historical plan-b trace above | Exact Q207 text, `known_as_of=null`, a distinct conversation, and empty context. The direct publish contains `151.28%`, the formula, both operands, and source references. The older plan-b publish is a separate `partial` result. | Direct confirmation of one successful no-cutoff UI path and its provenance. | One observed turn; no aggregate score and no substitution for the historical or candidate denominators. |

The verified trace profile records the loaded runtime and no observer errors,
but it does not prove hidden provider parameters or independent document gold.
Those limits remain part of the evidence interpretation.

## What the candidate numbers mean

The current no-cutoff report has 10/10 identity matches, but only three rows
are numerically gradable:

| Row | Expected state | Delivered components | Result |
|---|---|---:|---|
| Q321 / Q207-plan-a | full | 5/6 | Contract failure: formula missing; numeric result and operands are present. |
| Q322 / formula paraphrase | full | 4/4 | Pass for this exact fresh prompt. |
| Q327 / Q203-original | insufficient | 2/2 | Requested comparison and explanation limitations are present; one extra generic limitation is tracked separately. |

Therefore `required_components_delivered = 11/12` means
`(5 + 4 + 2) / (6 + 4 + 2)` across these three rows. It is a component
delivery rate for this candidate subset, not 11/12 catalog questions and not
product success. The corresponding `false_full = 0/3` has the same three-row
denominator.

Q303/Q323 omit the word “thuần” and require metric adjudication, so their
numeric result is not treated as fixed gold. Q304 is a formula-negation review
case. Q306/Q326 must not be compared with synthetic gross-profit values. Q308/
Q328 are source-role review cases and are not forced to be reference-only when
the exact lookup is complete. Q311/Q332 require their own live source or
relationship review. Q325 is an execution/no-published-answer case.

The candidate `wrong_merge` denominator is `0`: no distinct-fact merge control
was numerically graded. The separate same-fact/reference policy has
`duplicate_fact 0/1`; it must not be reported as a wrong merge. The Q203 gap
row has `missing_gaps 0/1` and `duplicate_gaps 0/1`; its extra generic notice
is separately `extra_unmapped_limitations 1/3` after the explicit two-root-gap
manual adjudication.

The main cutoff catalog report has six semantic-review rows, three
source-unavailable rows, and one no-published-answer row, so its numerical
denominator is `0`. A zero denominator means “not gradable under this run's
conditions”, not a zero delivery rate.

## Reproducible read-only reports

```text
python scripts/audit_delivery_acceptance.py
python scripts/audit_delivery_acceptance_live.py --catalog scripts/fixtures/delivery_acceptance_live_catalog.v1.jsonl --live-dir output/delivery_contract_20260914/live --output-dir output/delivery_contract_20260914/evaluation/live
python scripts/audit_delivery_acceptance_live.py --catalog scripts/fixtures/delivery_acceptance_live_catalog_no_cutoff.v1.jsonl --live-dir output/delivery_contract_20260914/live_no_cutoff_candidate --output-dir output/delivery_contract_20260914/evaluation/live_no_cutoff_candidate
```

The withheld catalog and gold remain reserved for a post-freeze run. If any
withheld case is used to debug a later product change, it must be relabeled as
diagnostic and cannot be claimed as unseen validation.

The saved full integration log still records the product's current regression
state separately from this acceptance inventory; it must be green before a
final release conclusion is made.
