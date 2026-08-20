# R2.5 exact-extract claim-to-citation verifier

> Date: 2026-07-21  
> Status: development contract/evaluation pass; serving disabled  
> Model use: none

## Outcome

R2 now has a real verifier that can create an auditable evidence decision from
a bounded retrieved chunk set. It does not accept similarity, FTS rank or a
caller-supplied chunk ID as proof. A claim is `verified` only when its exact raw
text occurs in a candidate chunk; the citation records the chunk, immutable
document version, page/section, source file and raw character offsets.

The verifier is deliberately narrow. It proves that a displayed extract and
its citation are bound to the source. It does not prove semantic entailment for
paraphrases, calculate ratios, reconcile documents or authorize an LLM-written
statement.

## Decision flow

```text
claim draft + bounded candidates
  -> validate claim identity/length
  -> exact raw extract search
       |-> match: verified + quote + offsets + citation ID
       |-> no match: not_found
       `-> invalid/unsafe shape: review_required
  -> EvidenceSufficiencyPolicy
       |-> verified inside scope: sufficient
       `-> otherwise: insufficient_evidence/review_required
```

Scope validation remains in `EvidenceSufficiencyPolicy`. Even a literal match
cannot become sufficient when its entity, period, version or document type is
outside the coverage decision.

## Contracts and implementation

- `backend/ai_knowledge/application/citations.py`
- `contracts/ai_knowledge/v1/claim_verification.schema.json`
- `contracts/ai_knowledge/v1/extractive_document_answer.schema.json`
- `contracts/ai_knowledge/v1/vn100_claim_citation_judgments.v1.json`
- `scripts/evaluate_r2_claim_citations.py`

Verifier ID: `exact-extract-claim-verifier/v1`.

The serialized verification result stores a SHA-256 of the claim instead of
repeating raw claim text. Citation quotes are bounded to 600 characters and at
most three citations. This artifact is still server-side/internal: production
must decide which source label and anchor are safe and accessible to the user.

`ExtractiveDocumentAnswerService` composes at most ten independently verified
claims. Publication is atomic: every claim must be sufficient or the complete
answer is `insufficient_evidence`/`review_required`. Duplicate claim IDs,
empty/oversized drafts and partially verified answers fail closed.

## Development evaluation

The 12-case dataset uses only development tickers ACB, HPG, MWG, IMP and SSI.
Eight positives are literal excerpts from active source chunks. Four negatives
change one digit while keeping the same candidate, so fuzzy or approximate
matching would fail the gate.

| Metric | Result |
|---|---:|
| Cases passed | 12/12 |
| Status accuracy | 1.000000 |
| Citation precision | 1.000000 |
| Citation completeness | 1.000000 |
| False verified | 0 |
| Fabricated/misaligned quotes | 0 |
| Scope violations | 0 |

The output is
`output/ai_knowledge_eval/claim_citation_development_20260721.json`.
No embedding, retrieval or LLM was executed by this isolated verifier test.

## Retrieval-to-citation evaluation

The same 12 cases were then run through the frozen BGE-M3 development index,
vector-primary lexical-agreement fusion and exact verifier. This test used real
query embeddings and real bounded retrieval instead of fixture-supplied
candidates:

| Metric | Result |
|---|---:|
| Retrieval support recall | 1.000000 |
| Verification status accuracy | 1.000000 |
| Citation precision | 1.000000 |
| Citation completeness | 1.000000 |
| False verified / fabricated quote / scope violation | 0 / 0 / 0 |
| Pipeline latency p50 / p95, excluding query embedding | 104.352 / 156.960 ms |
| Batch query embedding | 9.436 s |

The immutable inputs remain development-only; this is not an untouched
claim/citation holdout. The report is
`output/ai_knowledge_eval/retrieval_to_citation_development_20260721.json`.
Its SHA-256 is
`e140c012ffdeb3d649818f91f71be495c1eaf7d80180a617d5f886a4bc0a0453`.

## What remains before R2.5 is complete

1. Add difficult table cases spanning headers, units and continued pages.
2. Reserve an untouched claim/citation holdout before changing matching rules.
3. Measure user-visible citation precision, completeness and anchor usability.
4. Add rights/ACL-safe source-link rendering.
5. Keep semantic paraphrase and bounded LLM synthesis disabled until a separate
   entailment benchmark and provider-policy gate pass.

The subsequent document-disjoint claim/citation holdout passed 12/12 with all
quality metrics at 1.0 and all hard-zero checks at zero. See
[`R2_CLAIM_CITATION_HOLDOUT_20260721.md`](R2_CLAIM_CITATION_HOLDOUT_20260721.md).
This does not activate `document_qa`, the BGE index or any public Chat route;
the source-link/rights usability gate remains.
