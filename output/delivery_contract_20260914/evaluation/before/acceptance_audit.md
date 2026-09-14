# Delivery acceptance audit

Fixture: `D:\VSCode\AICHAT_STOCK\scripts\fixtures\delivery_acceptance.v1.json` (SHA-256 `f15c14524b40978876f50f8ff9d960fa56679279993deb9f8c871f88149fbf79`)

Gold is question-derived from the frozen questions, recorded planner payloads, and accepted source receipts. Normalizer output and renderer output are observations.

## Saved output results

| Case | Grade | Source | State | Components | Failure / reason |
|---|---|---|---|---:|---|
| Q207-plan-a | graded | available | full | 5/6 | component:growth:formula |
| Q207-plan-b | graded | available | partial | 5/6 | state:partial!=expected:full; component:growth:formula |
| Q207-paraphrase-formula | not_gradable | available | saved_artifact_unmatched_identity | 0/4 | saved_artifact_unmatched_identity |
| Q207-paraphrase-substitution | not_gradable | available | saved_artifact_unmatched_identity | 0/4 | saved_artifact_unmatched_identity |
| Q207-education-plus-numeric | not_gradable | available | saved_artifact_unmatched_identity | 0/5 | saved_artifact_unmatched_identity |
| Q207-multigoal-binding | not_gradable | available | saved_artifact_unmatched_identity | 0/4 | saved_artifact_unmatched_identity |
| Q203-original | graded | available | insufficient | 0/2 | component:change:limitation; component:explanation:limitation; missing_gap:missing-explanation; duplicate_fact:reference_display_count:2!=expected:1 |
| Q203-r1r2-reference | not_gradable | available | saved_artifact_unmatched_identity | 0/2 | saved_artifact_unmatched_identity |
| Q203-equal-values-dimensions | not_gradable | available | saved_artifact_unmatched_identity | 0/4 | saved_artifact_unmatched_identity |
| Q203-one-failure-multiple-consequences | not_gradable | available | saved_artifact_unmatched_identity | 0/2 | saved_artifact_unmatched_identity |
| Q203-independent-gaps | not_gradable | available | saved_artifact_unmatched_identity | 0/2 | saved_artifact_unmatched_identity |
| Q207-source-unavailable | not_gradable | unavailable | saved_artifact_unmatched_identity | 0/3 | saved_artifact_unmatched_identity |
| WITHHELD-Q207-01 | not_gradable | withheld | withheld_reserved | 0/0 | withheld_reserved |
| WITHHELD-Q203-01 | not_gradable | withheld | withheld_reserved | 0/0 | withheld_reserved |
| WITHHELD-Q207-02 | not_gradable | withheld | withheld_reserved | 0/0 | withheld_reserved |

## Metrics and denominators

- Required components delivered: `{'numerator': 10, 'denominator': 14, 'rate': 0.7142857142857143}`.
- False full: `{'numerator': 1, 'denominator': 3}`.
- Wrong merge: `{'numerator': 0, 'denominator': 0}`.
- Duplicate same-fact displays: `{'numerator': 1, 'denominator': 1}`.
- Missing gaps: `{'numerator': 1, 'denominator': 1}`.
- Duplicate gaps: `{'numerator': 0, 'denominator': 1}`.
- Graded case denominator: `3`; not gradable: `12`; catalog cases including reserved slots: `15`.

## Q207 effective-input comparison

| Constraint | Result |
|---|---|
| `same_user_text` | `True` |
| `same_ticker_and_locale` | `True` |
| `same_conversation_history` | `True` |
| `same_planner_provider` | `True` |
| `same_planner_model` | `True` |
| `same_numeric_planner_signature` | `True` |
| `ui_has_extra_education_obligation` | `True` |
| `numeric_goal_is_semantically_equivalent` | `True` |
| `state_diff_explained_by_obligation_shape` | `True` |

The saved traces have the same user text, resolved ticker/locale, provider, model, and numeric planner signature. Their conversation IDs are different and both contexts are empty. The UI planner adds an education-shaped obligation; that obligation shape explains the state difference but cannot be allowed to erase the direct formula deliverable.

## First red evidence

- Q207 has accepted source evidence and a verified derived claim containing the formula, while the published text omits the formula. This is a render/contract failure and a false `full`, not source unavailability.
- Q203 has source evidence for the same DGW fact in both routes, but the saved text repeats the value and emits overlapping missing-operation notices. This is a duplicate same-fact/gap-composition failure, not a missing-source verdict.

## Re-run

```text
python scripts/audit_delivery_acceptance.py
python backend/manage.py test ai_chat.tests_delivery_acceptance --settings=config.test_sqlite_settings
```
