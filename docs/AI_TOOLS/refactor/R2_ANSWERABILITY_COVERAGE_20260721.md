# R2.4 corpus coverage and answerability gate

> Date: 2026-07-21  
> Status: local deterministic gate implemented and evaluated; Chat integration disabled  
> Scope: `public / vn100-r2-pilot`

## Outcome

R2 now has a versioned corpus-coverage contract and a typed answerability gate
above embedding and retrieval. The gate consumes structured router obligations;
it does not infer intent with regex and does not ask a model to decide whether
the corpus contains a source.

Denied requests return `insufficient_evidence` with stable reason codes before
query embedding, FTS or pgvector is called. Covered requests resolve an exact
period and version set, then create the metadata filter used by retrieval.

This closes the out-of-corpus policy slice. It does **not** close the separate
confidence problem where a request is within corpus scope but retrieval fails
to find sufficient evidence.

## Contracts

- Coverage registry: `contracts/ai_knowledge/v1/vn100_corpus_coverage.v1.json`
- Retrieval request schema: `contracts/ai_knowledge/v1/retrieval_request.schema.json`
- Answerability decision schema: `contracts/ai_knowledge/v1/answerability_decision.schema.json`
- Evaluation judgments: `contracts/ai_knowledge/v1/vn100_answerability_judgments.v1.json`
- Canonical coverage manifest SHA-256:
  `2dc8629f38e3b91ec3fcdd214a83b2cffb362bc7f7647656c6f88418012e6583`

The coverage registry is explicitly `evaluation_only` and
`answer_eligible=false`. It describes retrieval scope and never grants source
rights or permission to publish an answer.

## Supported behavior

The pilot allows only `financial_document_evidence`. It routes or denies other
obligations with explicit reasons:

| Obligation | Decision reason |
|---|---|
| Structured financial fact | `route_to_structured_authority` |
| Live market data | `requires_live_market_data` |
| Live external/operational data | `requires_live_external_data` |
| External forecast | `requires_external_forecast` |
| Recommendation | `requires_recommendation_policy` |

Coverage checks tenant, corpus, locale, ticker, report type, consolidation
scope and exact/resolved period. Historical `known_as_of` requests fail closed
because source-publication timestamps have not passed audit.

## Evaluation

| Split | Cases | Accuracy | False retrieval | False denial | Hard-zero |
|---|---:|---:|---:|---:|---|
| Development | 16 | 100% | 0 | 0 | Pass |
| Holdout | 8 | 100% | 0 | 0 | Pass |

The cases cover allowed exact/latest document requests, Vietnamese/English/
Chinese query locales, live data, forecast, recommendation, structured
authority, unknown ticker/period/report/scope, point-in-time, tenant and corpus
boundaries.

Database drift validation also passed: 8 declared versions equal 8 active
retrieval-eligible versions and contain 577 searchable chunks. Any missing,
stale, undeclared or metadata-mismatched version fails the command.

## Runtime boundary

`CoverageGatedKnowledgeSearchService` evaluates the request first and accepts a
lazy query-embedding provider. A denied request therefore cannot consume BGE
CPU or touch retrieval repositories. The policy is application code; model
loading remains outside Chat ASGI.

The current Chat route does not call this R2 service. R2 stays gated until the
remaining R2.4/R2.5 and rights/ACL promotion conditions pass.

## Next gate

1. Keep the measured BGE candidate ceiling: Recall@20 0.90 and Recall@30 1.00.
2. Do not use the rejected GTE reranker 512-token profile; see
   `R2_RERANKER_BAKEOFF_20260721.md`.
3. Create a new retrieval candidate; do not reuse the rejected equal-weight
   RRF candidate.
4. Within-scope evidence sufficiency and bounded retrieval trace are now
   implemented locally; see `R2_RETRIEVAL_TRACE_EVIDENCE_GATE_20260721.md`.
5. Reserve a new untouched document-level retrieval holdout before tuning
   candidate v2.
