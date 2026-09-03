# ADR: R3 graph foundation and publication boundary

Status: accepted for local/offline R3.0 staging; not approved for Chat serving  
Date: 2026-09-03

## Context

R1 is the deterministic structured authority and R2 is the cited document
authority. Relationship questions need a separate evidence class, but the
restored 1,103-document development corpus does not yet have graph-safe issuer
identity, official publication timestamps or full-corpus source-rights records.
The graph must therefore start as a reviewable derived staging layer rather
than a new answer source.

## Decisions

1. PostgreSQL is the first graph store. PostgreSQL 18 is the restore and local
   evaluation profile for the official 1,103-document dump. PostgreSQL 16
   remains the compatibility baseline for generic application migrations until
   CI explicitly moves it. No Neo4j dependency is introduced in R3.0/R3.1.
2. An issuer is canonical only when its reviewed ticker/company identity and
   authoritative tax code agree. A missing, placeholder or inconsistent tax
   code makes that issuer graph-ineligible, without changing a valid R2
   document's publication state. People and organizations extracted from a
   document begin as derived identities and require explicit review.
3. The first predicate allowlist is exactly `HAS_BOARD_MEMBER`,
   `HAS_EXECUTIVE`, `HAS_SUBSIDIARY` and `HAS_ASSOCIATE`. Extractors cannot add
   predicates. Related-party, collateral, control inference and unrestricted
   multi-hop queries are deferred.
4. `reporting_period_end` identifies the source reporting scope.
   `known_as_of` is the official disclosure/publication time, not the local
   ingestion time. `valid_from`/`valid_to` represent stated relationship
   validity. Missing `valid_to` is open-ended only within the same reviewed
   release; it is not proof that a relation remains true forever. An edge with
   no official `known_as_of` cannot become graph-eligible.
5. Full-roster answers require an accepted relation-set coverage record with
   `completeness_status=complete`. The absence of an edge or a partial table is
   never converted into a complete negative answer.
6. Every edge retains immutable document-version/chunk evidence and an access
   policy key. Serving must re-evaluate current ACL and revocation state on
   every traversal. A historical policy snapshot is audit evidence only. The
   current `rights-pending` corpus cannot produce an active graph release.
7. Deterministic heading/table extraction is the R3.0 default. An external LLM
   may only produce bounded candidates after a frozen benchmark, provider data
   policy review and human review; it cannot publish edges or invent
   predicates. The online one-hop repository uses no LLM.
8. R3.1 is one hop, at most 100 examined/admitted edges per obligation, with a
   benchmarked latency/fan-out budget before promotion. Depth greater than one
   is deferred to R3.2.
9. Candidate and published records are separate. Chat must read only immutable
   relations belonging to the active compatible release, backed by accepted
   candidates, eligible entities, active answer-accepted source versions,
   searchable chunks, non-revoked evidence and an allowed access policy.
10. No R3 capability descriptor or route flag is added during R3.0. A graph
    release command, activation pointer and Chat wiring belong to later gates.

## Rollback and deletion

- A release is immutable. Rollback changes only the active release pointer to
  a previously accepted compatible release.
- Superseding or deleting an R2 source marks derived candidates and relations
  ineligible/tombstoned in a new reconciliation transaction; it never rewrites
  old audit evidence.
- A source-rights revocation is checked at query time and must deny the edge
  even before a replacement release is built.
- R3 tables and migrations are additive. Rolling back R3.0 removes no R1/R2
  document, chunk, embedding or projected structured fact.

## Promotion prerequisites

R3 remains disabled until the P0/P1/P2 gates in
`R3_READINESS_AND_EXECUTION_PLAN_20260902.md` pass, including identity and
temporal remediation, full-corpus source policy, reviewed one-hop gold sets,
immutable release publication, graph evidence delivery, and the frozen
relationship R2 baseline comparison.
