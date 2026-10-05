# R3 Entity Identity Mapping Runbook

Use this offline review path only after a reviewer has compared source evidence and determined that a pending
`source_occurrence` entity and an already-reviewed canonical entity are the same person or organization. A matching
name, ticker, or alias is not sufficient evidence. The command records a mapping decision; it does not approve the
relation, completeness, temporal, or rights gates and does not publish a release.

The canonical target must already have an accepted identity review whose recorded authority snapshot and evidence
artifact still match the entity. The mapping artifact uses the existing `ai-knowledge-graph-gate-review/v1`
contract and binds both endpoints:

```json
{
  "schema": "ai-knowledge-graph-gate-review/v1",
  "gate": "identity",
  "target_id": "<source_occurrence_id>",
  "canonical_entity_id": "<reviewed_canonical_entity_id>",
  "decision": "accepted",
  "passed": true,
  "reviewer_id": "<reviewer>",
  "reason": "<evidence-based identity rationale>",
  "evidence_artifacts": ["<source locator or evidence artifact>"]
}
```

Apply it with the source occurrence as the positional entity ID and the same canonical ID from the artifact:

```text
python manage.py review_graph_entity <source_occurrence_id> accepted --reviewer <reviewer> --reason-code identity_same_entity --reason "<evidence-based identity rationale>" --artifact <mapping-review.json> --canonical-entity-id <reviewed_canonical_entity_id>
```

The audit record is append-only and binds the source occurrence, canonical entity, authority snapshot, artifact path,
and artifact hash. The source occurrence itself remains pending and graph-ineligible. Its mentions and aliases remain
attached to that occurrence as row-level provenance; resolving `mention.entity` through the reviewed mapping yields
the canonical entity. Pending relation-candidate endpoints move to the canonical entity while their source version,
chunk, row, role, reporting period, valid dates, known time, and evidence remain intact.

Replaying the exact mapping artifact is idempotent. Restaging resolves the same source occurrence to the canonical
entity and reuses its candidate and mention. A conflicting mapping, missing or changed review artifact, cross-scope
target, terminal candidate/coverage, published source candidate, or same-period/candidate-key collision is refused;
the command does not merge conflicting assertions or rewrite published relations. Review effective dates only when
the source supplies them explicitly; reporting-period boundaries do not establish relationship validity.

## Staging and replay

New unreviewed entities are keyed as source occurrences using the source version, chunk, entity type, normalized
name, and source row. Identical names in different rows or filings therefore remain separate until review establishes
their identity. Replaying the same source row reuses its occurrence, candidate, mention, and coverage binding. Exact
legacy Q1 observations can also reuse their existing candidate ID when the source row and its reviewed canonical
endpoint still match. Ambiguous duplicate rows, changed assertion attributes or dates, or an unverified endpoint fail
closed rather than creating a name-based merge.

Coverage evidence binds each candidate ID to its document version and chunk. A same-count change to any of those
bindings is coverage drift. Restaging verifies that a terminal accepted or rejected coverage decision still matches
the complete binding and cardinality, then preserves that decision. Drift requires reconciliation and a new review;
restaging does not replace the prior decision or its evidence.

## Proof checks and mutation ordering

Candidate acceptance and release rebuild the occurrence mapping from the latest identity decision, its unchanged
artifact bytes, the candidate's exact source row/version/chunk, and the recorded mention IDs. A changed or missing
mapping proof makes the candidate ineligible and blocks acceptance or release. Rejection and revocation remain
available so an invalid proof cannot prevent operators from closing or withdrawing an assertion.

Graph mutations serialize within one tenant and corpus in a database transaction. Staging, identity and relation
review, source and coverage review, reconciliation, review-plan application, and release selection/activation use
the same PostgreSQL transaction advisory lock before decision reads or row locks. Cross-scope identity mappings are
refused before locking the target entity. SQLite keeps the same workflows without a database advisory lock.

Review-plan artifacts are immutable at their target path. Materialization preflights all destinations and refuses
conflicting bytes without overwriting historical artifacts. Use a fresh artifact directory for a revised plan.
Reapplying an artifact is idempotent only while it is the latest decision and the target still reflects that
decision; an older artifact superseded by a later decision is refused as stale.

## Period-only graph queries

For a date-only `as_of` query, a relation may match through an explicit `valid_from` on or before that date. If
`valid_from` is absent, the reporting period end can provide a bounded fallback only when it is known and is on or
before the query date. If both dates are missing, the relation is not available to that historical query. An explicit
`reporting_period_end` selector keeps its existing period-specific behavior, and an explicitly supplied retrospective
`valid_from` remains authoritative. Publication or review time does not substitute for either business date.
