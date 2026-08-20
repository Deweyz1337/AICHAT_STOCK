# R2.5 safe source-link and ACL gate

> Date: 2026-07-21  
> Status: mechanism passed locally; Compliance/Data approval pending  
> Serving: disabled

## Outcome

The citation layer can now derive a user-facing locator without exposing a
filesystem path, source URI or object key. It emits a versioned internal route
only when all of these conditions are true:

1. the exact immutable document version has a publication-policy record;
2. source rights are explicitly `approved`;
3. the document version has `answer_acceptance=accepted`;
4. the request satisfies its `public`, `authenticated` or `tenant_private`
   access class;
5. a valid page anchor exists.

Every failed condition returns a denied locator with the source ID, link,
label, page and section removed. The resolver does not return raw
`source_file`, `source_uri`, local paths or storage identifiers.

## Implemented artifacts

- Resolver: `backend/ai_knowledge/application/source_links.py`
- Locator schema: `contracts/ai_knowledge/v1/safe_citation_locator.schema.json`
- Policy schema: `contracts/ai_knowledge/v1/source_publication_policy.schema.json`
- Current registry: `contracts/ai_knowledge/v1/vn100_source_publication_policy.v1.json`
- Policy judgments: `contracts/ai_knowledge/v1/source_link_policy_judgments.v1.json`
- Evaluator: `scripts/evaluate_r2_source_links.py`
- Evidence: `output/ai_knowledge_eval/source_link_acl_gate_20260721.json`

The publication registry is complementary to database ingestion metadata. The
existing database intentionally does not pretend to contain a rights decision
that has never been made.

## Evaluation

| Gate | Result |
|---|---:|
| Policy allow/deny matrix | 8/8 |
| Active document versions matched by registry | 14/14 |
| Rights-pending documents denied | 14/14 |
| Available real source links | 0 |
| Path/URI leakage | 0 |
| Backend tests | 45/45 |

The policy matrix covers approved public access, pending/rejected rights,
answer ineligibility, authentication, cross-tenant denial, owner-tenant access
and missing page anchors. Duplicate versions/source IDs and unsafe source IDs
are rejected at the policy boundary.

## What this result does not authorize

No source is approved for user-visible linking. At evaluation time all 14
active document versions have `answer_acceptance=pending`, and all registry
records have `rights_status=pending`. Engineering must not convert those states
to approved based on successful technical tests.

The internal route is a safe locator contract, not a live download endpoint.
Do not implement or enable the controller until the backing immutable artifact,
rights, access class, retention/takedown owner and authorization behavior are
approved.

## Remaining release gate

1. Compliance/Data records a decision for every immutable document version.
2. The answer-acceptance and human-usefulness review independently passes.
3. Implement a controller that authenticates, re-reads policy server-side,
   checks tenant access, validates the page, and streams only an authorized
   immutable artifact.
4. Test forced browsing, source-ID enumeration, tenant switching, superseded
   versions, takedown propagation and page-anchor usability.
5. Keep `chat_serving_enabled=false` until these gates pass.
