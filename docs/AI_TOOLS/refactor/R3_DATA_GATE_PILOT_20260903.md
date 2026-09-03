# R3 diversified data-gate pilot

Status: staged for review; no company passes all gates; Chat R3 remains disabled.

## Scope and result

The pilot uses 15 companies across banking, securities, technology, retail,
industrial/materials, consumer, utilities, logistics, seafood and oilfield
services. It is defined by
`evaluation/graph/r3_pilot_20260903.json` rather than router keywords.

Deterministic staging produced:

- 426 relation candidates;
- 51 relation-set coverage records;
- 11 companies with at least one candidate;
- four extraction gaps: `HPG`, `DGC`, `PNJ`, `VHC`;
- zero eligible candidates and zero graph releases.

The actionable review queue contains:

| Gate | Pending targets |
|---|---:|
| Identity | 275 entities |
| Official publication / `known_as_of` | 27 source versions |
| Source rights/access | 27 source versions |
| Relation evidence | 426 candidates |
| Roster/list completeness | 51 coverage records |

The full IDs are stored in
`docs/AI_TOOLS/refactor/artifacts/r3_pilot_gate_audit_20260903.json`.

## Gate rules

1. **Identity:** a reviewer must bind the issuer/person/organization to an
   authority-backed identity. Consistent text or tax-code metadata is a useful
   candidate, not automatic acceptance.
2. **Temporal:** ingestion `published_at` is not an official public disclosure
   timestamp. Acceptance requires a timezone-aware official `known_as_of` and
   evidence artifact.
3. **Rights:** `urn:sha256` provenance does not grant display/model rights.
   Acceptance requires a concrete approved access-policy key and evidence.
4. **Relation and completeness:** every candidate requires evidence-span
   review. An exhaustive list additionally requires the reviewed expected
   cardinality to equal the extracted cardinality.

Latest decisions are append-only. A later rejection or source revocation
recomputes eligibility; it does not erase earlier audit history. No command in
this phase creates or activates a graph release.

## Decision

Do not start Chat integration or claim P1 data readiness yet. First review a
smaller evidence-rich slice of the queue (recommended: FPT, VCB, SSI, VNM and
BMP), resolve the four extraction gaps independently, and rerun the strict
gate audit. P1 release/traversal work begins only after at least one diversified
slice passes all gates without policy overrides.
