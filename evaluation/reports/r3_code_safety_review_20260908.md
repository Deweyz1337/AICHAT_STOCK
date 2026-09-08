# R3 code safety review — 2026-09-08

## Changes

- Restaging accepted coverage now requires exact equality between extracted
  object IDs and accepted candidate object IDs in the same tenant, corpus,
  subject, predicate and reporting period. Missing reviewed membership and
  equal-cardinality identity changes abort the transaction. The existing
  coverage row is locked during this check.
- The preservation test now reuses the actual parser identity and asserts that
  no duplicate candidate is created. Same-name/different-ID identities require
  reconciliation rather than implicit name-based equivalence.
- A single person's role can retain parenthesized dated continuation lines
  after HTML breaks. Ambiguous multi-person column mismatches remain rejected.
  Standard tables also retain the role's temporal bounds; TGĐ is recognized.
- R2/R3 fusion includes claims and receipts only from useful components with
  evidence. Telemetry intersects component receipt IDs with the final answer's
  receipts and requires a useful final answer state.

## Verification

- Full SQLite chatbot/knowledge suite before the final standard-table case:
  762 tests total, 759 passed, 3 skipped.
- Final parser suite: 20 tests passed, including the added standard-table case.
- No live corpus staging, gate approval or publication was performed.

## Limits and next work

The membership check uses current accepted candidates, not a new immutable
membership snapshot. No automatic identity merge or reconciliation is added.
Coverage groups absent from an extraction are not treated as deletion requests.
SQLite tests do not verify PostgreSQL locking or nulls-distinct constraints.

Next: inspect legacy FRT merged-name candidates against source chunks, prepare
auditable reconciliation, and verify identity/time/rights before gate review.
