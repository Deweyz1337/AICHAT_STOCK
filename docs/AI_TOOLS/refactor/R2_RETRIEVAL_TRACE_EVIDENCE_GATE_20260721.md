# R2.4 RetrievalTrace v1 and evidence-sufficiency gate

> Date: 2026-07-21  
> Status: local contract and development audit pass; serving disabled  
> Architecture decision: unchanged; BGE-M3 index remains staged

## Outcome

R2 now separates three decisions that were previously easy to conflate:

1. `AnswerabilityDecision`: is the request inside the declared corpus scope?
2. Retrieval ranking: which bounded chunks are the best candidates?
3. `EvidenceSufficiencyDecision`: has an explicit verifier confirmed that a
candidate supports the requested claim?

A high FTS score, vector similarity, fusion score or reranker score is not
proof of claim support. With candidates but no verifier, the result is
`review_required`, not `sufficient`. Only verified supporting chunk IDs inside
the bounded, scope-valid candidate set can become `sufficient`. Every
`verified` or `not_found` outcome also requires a versioned `verifier_id`;
anonymous verifier claims fail closed as `review_required`.

## Contracts and code

- `backend/ai_knowledge/application/evidence.py`
- `contracts/ai_knowledge/v1/evidence_sufficiency_decision.schema.json`
- `contracts/ai_knowledge/v1/retrieval_trace.schema.json`
- `contracts/ai_knowledge/v1/vn100_insufficient_evidence_judgments.v1.json`
- `scripts/evaluate_r2_evidence_sufficiency.py`

`RetrievalTrace v1` records the coverage decision, index ID, bounded candidate
metadata, channel ranks/scores, retrieval configuration, latency and evidence
decision. It does not contain raw query text, chunk content, source URI or
source file path. It is a server-side diagnostic contract and must not be
serialized into the public Chat response/SSE contract.

The existing score-based `HybridRetrievalResult.insufficient_evidence` field is
retained only as a legacy experiment diagnostic. It is not an authorization to
publish an answer and is not consumed by the new evidence policy.

## Development negative set

The previous negative fixture contained live-price, forecast, product-price
and recommendation questions. Those are out-of-corpus obligations already
handled by the coverage gate, so they did not test the remaining problem.

The replacement contains ten development-only cases across ACB, SSI, HPG, MWG
and IMP. Every case targets a covered immutable version and period but asks for
granularity absent from that pinned financial statement, such as market share,
monthly operating volume, branch-level NPL, province-level store count or
production-line utilization.

Audit controls:

- all five Markdown SHA-256 values equal their declared `document_version_id`;
- all five heading inventories equal the frozen counts;
- each listed Vietnamese/English concept has zero full-file literal hits;
- level 1-3 headings were reviewed for plausible adjacent disclosure sections;
- absence applies only to the pinned financial-statement corpus, not to annual
  reports, IR material, exchange disclosures or external databases.

Evaluation result:

| Check | Result |
|---|---:|
| Development cases | 10 |
| Passed | 10 |
| Failed | 0 |
| False `sufficient` | 0 |
| Retrieval/model execution | Not run; contract/source audit only |

The output is
`output/ai_knowledge_eval/evidence_sufficiency_development_20260721.json`.
This dataset is development evidence and must not be presented as an untouched
holdout.

## Safety behavior

| Situation | Decision |
|---|---|
| Corpus coverage denied | `insufficient_evidence / coverage_denied` |
| No bounded candidates | `insufficient_evidence / no_candidates` |
| Entity/period/version leak | `insufficient_evidence / retrieval_scope_violation` |
| Candidates exist, verifier not run | `review_required / verifier_not_run` |
| Verifier has no auditable identity | `review_required / verifier_identity_required` |
| Verifier finds no support | `insufficient_evidence / verified_support_not_found` |
| Verifier support is outside candidates | `insufficient_evidence / verified_support_not_retrieved` |
| Verified support is inside candidates | `sufficient / verified_support_present` |

## What this does not complete

- It does not choose or activate hybrid fusion candidate v2.
- It does not promote the BGE-M3 staging index.
- It does not implement claim-to-citation verification or document answering.
- It does not validate user/tenant rights for production source serving.
- It does not create or consume the next untouched retrieval holdout.

## Next gate

1. A new document-level untouched holdout has been sealed before candidate-v2
   evaluation.
2. Fusion candidate v2 was selected and reproduced on development only while
   preserving entity/period/version hard-zero behavior.
3. The isolated 222-vector index completed and the frozen candidate passed its
   one-shot holdout gate with Hit@10 0.916667, Recall@30 1.0 and zero scope
   violations.
4. Begin R2.5 with an extractive claim-to-citation
   verifier that can supply real `verified`/`not_found` decisions.
5. Keep Chat integration and index activation disabled until rights/ACL and the
   complete R2 promotion gate pass.
