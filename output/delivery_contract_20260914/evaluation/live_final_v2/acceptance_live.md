# Fresh live delivery acceptance audit

Fixture: `D:\VSCode\AICHAT_STOCK\scripts\fixtures\delivery_acceptance.v1.json` (SHA-256 `f15c14524b40978876f50f8ff9d960fa56679279993deb9f8c871f88149fbf79`)
Catalog: `scripts\fixtures\delivery_acceptance_live_catalog_no_cutoff.v1.jsonl` (SHA-256 `bacd4f77d26ff752b787d7299703731e1cef0d30568e0d4aacbab298ed3396e5`)
Evidence class: `fresh_live_saved_snapshot`.

Fresh identity requires the catalog ID mapping and exact saved request question. The new turn ID is evidence only; historical recorded-plan IDs are not reused.

| Catalog | Fixture gold | Class | Status | Source | State | Components | Reason / failures |
|---|---|---|---|---|---|---:|---|
| Q321 | Q207-plan-a | numeric_acceptance | graded | available | full | 6/6 |  |
| Q322 | Q207-paraphrase-formula | numeric_acceptance | graded | available | partial | 4/4 | state:partial!=expected:full |
| Q323 | Q207-paraphrase-substitution | semantic_review | semantic_review | review_only | insufficient | 0/0 | review_only_not_numerically_gradable |
| Q324 | None | semantic_review | semantic_review | review_only | partial | 0/0 | review_only_not_numerically_gradable |
| Q325 | Q207-education-plus-numeric | numeric_acceptance | graded | available | full | 5/5 |  |
| Q326 | Q207-multigoal-binding | semantic_review | semantic_review | review_only | partial | 0/0 | review_only_not_numerically_gradable |
| Q327 | Q203-original | numeric_acceptance | graded | available | insufficient | 1/2 | component:change:limitation; missing_gap:missing-comparison; extra_unmapped_limitation:1 |
| Q328 | Q203-r1r2-reference | semantic_review | semantic_review | review_only | partial | 0/0 | review_only_not_numerically_gradable |
| Q331 | None | semantic_review | semantic_review | review_only | insufficient | 0/0 | review_only_not_numerically_gradable |
| Q332 | None | semantic_review | semantic_review | review_only | insufficient | 0/0 | review_only_not_numerically_gradable |

## Numerical denominators

- Numerical cases: `4`; semantic review: `6`; not gradable: `0`.
- Required components delivered: `{'numerator': 16, 'denominator': 17, 'rate': 0.9411764705882353}`.
- False full: `{'numerator': 0, 'denominator': 4}`.
- Wrong merge: `{'numerator': 0, 'denominator': 0}`; duplicate same-fact: `{'numerator': 0, 'denominator': 1}`.
- Missing gaps: `{'numerator': 1, 'denominator': 1}`; duplicate gaps: `{'numerator': 0, 'denominator': 1}`.
- Extra unmapped limitation notices (separate UX finding): `{'numerator': 1, 'denominator': 4}`.
- Source unavailable: `0`; completed without published answer: `0`.

Q306 is review-only and is never compared with synthetic gross-profit numbers. Q308 is review-only and is never failed for omitting a reference role when its exact live lookup is complete.

## Re-run

```text
python scripts/audit_delivery_acceptance_live.py --catalog scripts/fixtures/delivery_acceptance_live_catalog.v1.jsonl --live-dir output/delivery_contract_20260914/live --output-dir output/delivery_contract_20260914/evaluation/live
```
