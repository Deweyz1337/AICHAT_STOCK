# R2 full-corpus batch audit — final rerun 2026-07-22

> Scope: VN100 batches 01–10, local staging only  
> Decision: source/artifact gate passed; retrieval and answer acceptance remain unpromoted  
> Serving/deployment: not performed

## Outcome

| Gate | Result |
|---|---:|
| Batches audited | 10 / 10 |
| Documents audited | 293 / 293 |
| Mechanical validation | 293 passed |
| BS/IS/CF/notes structure | 293 passed |
| Source-evidence ready | 293 / 293 |
| Prior hash-pinned visual evidence | 262 |
| Direct text-PDF sampled matches | 31 |
| Missing source | 0 |
| Unresolved source/scope mismatch | 0 |
| Retrieval judgment candidates | 582, review-required |
| Integrity failures | 0 |
| Artifact gate | passed |
| Source acceptance readiness | ready |
| Retrieval/answer acceptance promoted | 0 / 0 |

The final validator reports `artifact_gate_passed=true` and
`acceptance_ready=true`. This means the immutable corpus and source evidence are
ready for the next review gate. It does **not** mean that retrieval labels,
answer quality, rights or production serving have been approved.

## Corrections completed

- Acquired and reviewed the remaining annual/Q1/off-cycle source PDFs. PVD 2025,
  SBT fiscal year ended 2024-06-30 and TCH fiscal year ended 2024-03-31 are
  pinned by PDF hash and reviewed pages.
- Reconstructed POW 2025 from its two declared source components (21 + 36
  pages). The audit now treats an ordered multi-PDF declaration as one composite
  source identity and samples pages across the combined 57-page sequence.
- Corrected BSI 2024, CTS 2024 and EVF 2024 from `HN` to `SINGLE`. Official
  disclosure/PDF evidence shows company-level financial statements, while the
  normalized Markdown had been assigned consolidated metadata incorrectly.
  Each corrected document has a new hash and points to its previous immutable
  version through `supersedes_document_version_id`.
- Rebuilt corpus checksums, manifest and the deterministic 10-batch plan. The
  standalone corpus validator now passes 293 documents with zero errors.

## Evidence controls

- Source decisions are valid only for the exact tuple of output file, source
  PDF SHA-256, page count and reviewed pages.
- Filename/page-count similarity never promotes a source by itself.
- Composite sources use an order-sensitive composite hash and retain each
  component path, hash and page count.
- Query candidates reference only source-ready immutable document versions and
  valid page anchors.
- Technical source acceptance does not imply publication/display/embedding
  rights or answer acceptance.
- Missing/placeholder/conflicting tax codes remain a separate R3 Graph entity-
  resolution concern; they do not block ticker-scoped R2 retrieval.

## Authoritative artifacts

- Batch plan: `contracts/ai_knowledge/v1/vn100_full_corpus_audit_batches.v1.json`
- Visual decisions: `contracts/ai_knowledge/v1/vn100_*_visual_source_decisions.v1.json`
- Batch audits and 582 candidates:
  `output/ai_knowledge_eval/vn100_full_corpus_audit_20260721`
- Corpus validation: `corpus_validation_after_scope_correction.json`
- Final integrity decision: `audit_validation.json`
- Audit generator: `scripts/audit_r2_corpus_batches.py`
- Fail-closed validator: `scripts/validate_r2_corpus_batch_audits.py`

## Next execution order

1. Curate a balanced full-corpus retrieval benchmark from the 582 generated
   candidates. Reject generic headings, rewrite investor-style questions and
   preserve document-level development/holdout separation.
2. Freeze the reviewed judgment contract. Candidate generation alone must not
   set retrieval acceptance.
3. Close rights/ACL/source-display policy independently for the documents that
   may be embedded and served.
4. Build a staging BGE-M3 index only for the approved set, using the already
   pinned preprocessing/model/dimension manifest for both document and query
   embeddings.
5. Run lexical/vector/hybrid retrieval plus citation and abstention gates on the
   frozen development/holdout sets.
6. Promote immutable versions batch-by-batch only after the explicit retrieval
   acceptance artifact passes. Keep answer acceptance and serving disabled
   until their own gates pass.

The source-audit phase is complete. The current blocker is benchmark and product
acceptance, not source acquisition.

## Retrieval-review packet status

The first fail-closed curation pass is available under
`output/ai_knowledge_eval/vn100_retrieval_judgment_review_20260722`: 10 packets,
582 candidates, 80 development tickers and 20 ticker-disjoint holdout tickers.
Preflight marks 277 generic/broad headings for mandatory rewrite. Packet
validation passes with zero provenance/split/page/hash failures and confirms
`acceptance_promoted=false`.
