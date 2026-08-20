# R2 Sealed60Y release review — 2026-07-26

## Decision

**BLOCKED for production finalization.**

This is a local release decision only. No push, GitHub Actions run, VPS
mutation, production database change, release finalization or deployment was
executed.

The exactly-once Sealed60Y run was frozen before its first request and is now a
revealed development regression set. It must never be presented as a fresh
sealed holdout again.

## Immutable sealed result

| Measure | Result |
|---|---:|
| Source audit | 60/60 verified |
| Catalog validation | 0 failures |
| Transport | 60/60 |
| Automated strict product gate | 50/60 |
| Mean / median / p95 / max | 292.9 / 264 / 529 / 547 ms |
| Request-time LLM / embedding / reranker calls | 0 / 0 / 0 |
| Explicit human decisions | 60/60 |

Human review classified the ten strict mismatches as:

- 4 product defects: `sealed60y-02`, `sealed60y-03`, `sealed60y-23`,
  `sealed60y-35`;
- 4 source/metadata defects: `sealed60y-04`, `sealed60y-10`,
  `sealed60y-37`, `sealed60y-40`;
- 2 corrected golden degradation expectations: `sealed60y-59`,
  `sealed60y-60`.

The four product defects were:

1. percentage-column queries selecting a monetary total instead of `%`
   (`02`, `03`, `23`);
2. the phrase “Bị giảm giá trị riêng lẻ” being misclassified as a request for
   separate financial statements, excluding the correct consolidated BVH table
   (`35`).

## Remediation

The remediation stays in the deterministic architecture:

- simple explicit columns are represented as typed column constraints;
- `%` is normalized to the canonical `percentage` unit preference;
- table-title anchors, hierarchical row and column constraints are intersected
  before coordinate resolution;
- “riêng lẻ” changes document scope only in an explicit report phrase such as
  “báo cáo tài chính riêng lẻ”, not when it is part of a table-column label;
- calculated totals beginning with “Tổng … và …” remain aggregations when
  multiple named rows are present, while published `Cộng/Tổng cộng` rows remain
  point lookups.

No LLM, embedding model or reranker was introduced to patch these defects.

## Revealed development replay

After remediation, Sealed60Y was replayed only as a development regression:

| Measure | Result |
|---|---:|
| Transport | 60/60 |
| Automated strict product gate | 54/60 |
| Known materially wrong numeric answers | 0 |
| Request-time model calls | 0 |

The six remaining strict mismatches are not known product-answer defects:

- `04`: several materially different tables share the same title, row, column
  and period; clarification is safer than selecting one arbitrarily;
- `10`: the question requests `2025-01-01` while the frozen expected set also
  requires two `2025-12-31` cells;
- `37`, `40`: values and arithmetic are correct but citation resolves to a
  materially equivalent duplicate document/table copy;
- `59`, `60`: the response correctly fails closed with zero claims but reports
  `no_publishable_claims` instead of an empty degradation reason.

This replay is remediation evidence, not a replacement release holdout.

## Regression and release gate

- Focused architecture/catalog/release tests: 107/107 passed before the final
  release run.
- Approved isolated full suite:
  `ai_chat + ai_knowledge` with `config.test_sqlite_settings`: 432/432 passed.
- Frozen artifact bindings, catalog validation, direct source audit, result
  contract, published lineage, review completion, transport and zero-model-call
  gates pass.
- The release remains blocked by the four defects in the immutable exactly-once
  run. Finalization was not executed.

The default Django test profile also attempted to contact the external
`openclaw` PostgreSQL database and timed out. This is test-environment evidence,
not a code failure; the normative release command uses the isolated SQLite
profile recorded above.

## Required next release step

1. Keep Sealed60X and Sealed60Y as revealed regression suites.
2. Preserve the Sealed60Y raw report, hashes, decisions and blocked gate.
3. Build a new anti-overlap Sealed60Z catalog from unused questions,
   coordinates and material targets.
4. Complete independent direct-source audit and freeze Sealed60Z before the
   first request.
5. Execute Sealed60Z exactly once.
6. Finalize the local R2 release bundle only if the new run has zero product,
   parser, transport, lineage and safety defects and all other R2 gates pass.

Production deployment remains a separate, explicitly authorized step.
