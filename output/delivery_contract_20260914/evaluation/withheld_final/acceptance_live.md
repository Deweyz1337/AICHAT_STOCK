# Fresh live delivery acceptance audit

Fixture: `D:\VSCode\AICHAT_STOCK\scripts\fixtures\delivery_acceptance.v1.json` (SHA-256 `f15c14524b40978876f50f8ff9d960fa56679279993deb9f8c871f88149fbf79`)
Catalog: `scripts\fixtures\delivery_acceptance_withheld_20260914.v1.jsonl` (SHA-256 `d6993eef75798b8a3e9a66ced7c8841342e97d0b0035e81ee2a523d48413a513`)
Evidence class: `fresh_live_saved_snapshot`.

Fresh identity requires the catalog ID mapping and exact saved request question. The new turn ID is evidence only; historical recorded-plan IDs are not reused.

| Catalog | Fixture gold | Class | Status | Source | State | Components | Reason / failures |
|---|---|---|---|---|---|---:|---|
| Q401 | None | semantic_review | semantic_review | review_only | partial | 0/0 | review_only_not_numerically_gradable |
| Q402 | None | semantic_review | semantic_review | review_only | partial | 0/0 | review_only_not_numerically_gradable |
| Q403 | None | semantic_review | semantic_review | review_only | full | 0/0 | review_only_not_numerically_gradable |

## Numerical denominators

- Numerical cases: `0`; semantic review: `3`; not gradable: `0`.
- Required components delivered: `{'numerator': 0, 'denominator': 0, 'rate': None}`.
- False full: `{'numerator': 0, 'denominator': 0}`.
- Wrong merge: `{'numerator': 0, 'denominator': 0}`; duplicate same-fact: `{'numerator': 0, 'denominator': 0}`.
- Missing gaps: `{'numerator': 0, 'denominator': 0}`; duplicate gaps: `{'numerator': 0, 'denominator': 0}`.
- Extra unmapped limitation notices (separate UX finding): `{'numerator': 0, 'denominator': 0}`.
- Source unavailable: `0`; completed without published answer: `0`.

Q306 is review-only and is never compared with synthetic gross-profit numbers. Q308 is review-only and is never failed for omitting a reference role when its exact live lookup is complete.

## Re-run

```text
python scripts/audit_delivery_acceptance_live.py --catalog scripts/fixtures/delivery_acceptance_live_catalog.v1.jsonl --live-dir output/delivery_contract_20260914/live --output-dir output/delivery_contract_20260914/evaluation/live
```
