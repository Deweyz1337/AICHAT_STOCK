# R3 gated Chat runtime — 2026-09-05

## Decision

The R3 relationship runtime is implemented and testable through Chat, but it
remains a gated capability. Code readiness and data-release readiness are two
different conditions:

- code readiness: passed;
- real graph publication: not passed because the staged corpus still requires
  human review and an active graph release.

No pending graph candidate was auto-approved or published by this change.

## Runtime architecture

```text
User query
  -> entity resolver + obligation compiler
       -> typed relationship predicates
          HAS_BOARD_MEMBER | HAS_EXECUTIVE
          HAS_SUBSIDIARY | HAS_ASSOCIATE
       -> deterministic operation
          lookup | complete_set | count/count_compare
          set_intersection | set_difference | temporal_diff
  -> multi-candidate coverage router
       -> exact active-release graph coverage: R3
       -> absent/unresolved graph + eligible document evidence: R2 fallback
       -> classification/rights/report-context request: R3 + R2 fusion
  -> R3 repository
       -> accepted issuer identity
       -> one ACTIVE immutable graph release
       -> accepted and eligible relation candidates/entities
       -> accepted, active, non-revoked source evidence
       -> tenant/access-policy and known-as-of filters
       -> completeness gate for exhaustive conclusions
  -> deterministic list/count/set operation
  -> evidence-bound claims + P0 obligation validation
  -> full | partial | insufficient (fail closed)
```

The LLM is not the authority for R3 facts and is not used to invent missing
edges. R3 reads reviewed graph relations and computes supported set operations
deterministically. R2 remains the document authority for explanatory context.

## Routing behavior

1. A relationship question compiles into one or more typed graph predicates.
2. The router probes the active graph release and, when available, R2 document
   coverage. Candidate selection ranks coverage before authority score.
3. Exact R3 coverage has authority score `1.0`; exact R2 relationship fallback
   has `0.85`, so the graph wins when both are exact.
4. If R3 is absent and R2 has eligible evidence, the request falls back to R2.
5. Questions whose answer requires both the relationship and its BCTC
   classification/evidence execute both routes and merge only evidence-bound
   claims.
6. Follow-up turns can inherit the previous verified graph predicates, so a
   question such as “Trong số đó ai là Chủ tịch?” does not require the user to
   repeat “HĐQT”.

## Safety and completeness rules

- No ACTIVE release means no R3 evidence is served.
- Retired releases are never served.
- Rejected/ineligible entities, candidates or source versions are excluded.
- Access policies are checked inside the repository.
- A request for “toàn bộ”, a count, intersection, difference or exhaustive
  roster requires accepted `COMPLETE` relation-set coverage.
- An empty result is not presented as “không có” unless every required set is
  complete for a compatible period.
- Temporal diff currently abstains unless two verified time points are
  available; the runtime does not fabricate the missing comparison point.

## Automated verification

- Contract validation: 14 schemas, 5 P0 manifests and 1 skill catalog passed.
- Focused R3 suite: 14/14 passed, including HTTP feature-gate alignment,
  explicit R3 admission, active/retired release behavior, completeness and
  evidence-preserving set intersection.
- Cross-train regression: 154/154 passed across R1 routing safety, R2
  qualitative/table execution, R3 foundation/models/reconciliation/data gates
  and typed-query planning.
- Router catalog: 240 total questions; 224 expected graph/fusion questions;
  224/224 contain an R3 candidate; 0 missing.

The router catalog uses simulated exact R2/R3 probes. It validates compilation
and candidate selection, not the contents of the real restored corpus.

A read-only check of the database selected by the current local Chat profile
(`sqlite`, temporary E2E database) returned `0` active graph releases, `0`
published relations, `0` accepted and eligible candidates, and `0` accepted
complete relation sets. The restored PostgreSQL corpus is not selected by that
profile. Therefore the live UI must still abstain for real R3 questions even
though the route and runtime code are enabled.

## Remaining blockers before a real manual R3 answer

1. Restore/connect the intended PostgreSQL corpus and confirm its source
   versions are active and accepted.
2. Resolve issuer identity, official known-as-of time, source rights and
   relation/evidence reviews for staged candidates.
3. Review and accept completeness per issuer, predicate and reporting period.
4. Build an immutable graph release manifest, activate exactly one release and
   verify source-revocation reconciliation.
5. Run the 240-question catalog against that real release and inspect semantic
   answers, not only route selection.

Until those steps pass, a local UI request may correctly show R3 but return an
insufficient/no-active-evidence response. That is expected fail-closed behavior,
not proof that routing failed.
