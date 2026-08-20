# R2 full VN100 Markdown corpus staging

> Date: 2026-07-22 final reconciliation  
> Status: mechanical/source staging passed; retrieval/answer acceptance pending  
> Serving/embedding: disabled

## Outcome

The complete available audited package at
`D:\Q126_25Y_24Y_vn100 audited` was processed locally. Three incorrect scope
labels were corrected as new immutable versions; the original versions remain
traceable as superseded history. Package validation reports:

- 293 Markdown documents for 100 tickers;
- 7 explicitly missing targets, so documents plus missing targets equal the
  declared 300-report target;
- 10 recorded exclusions;
- empty quarantine;
- zero validation errors and 24 warnings, primarily missing tax codes that are
  acceptable for ticker-scoped R2 but block Graph entity promotion.

The initial preflight against the existing evaluation database found 14
expected cross-corpus immutable-version collisions. No write was attempted.
Rather than alter the pilot/holdout evidence, a separate PostgreSQL 16 database
named `tradingweb_knowledge_full_staging` was created and migrated.

## Staging result

| Invariant | Result |
|---|---:|
| Current versions expected / staged | 293 / 293 |
| Historical scope-corrected versions | 3 superseded |
| Pages expected / chunks | 21,220 / 21,220 |
| Lifecycle `staged` | 293 |
| Mechanical acceptance | 293 accepted |
| Retrieval acceptance | 293 pending |
| Answer acceptance | 293 pending |
| Active versions | 0 |
| Searchable chunks | 0 |
| Embeddings | 0 |
| Failed or unfinished jobs | 0 |
| Validation failures | 0 |

Database size after text/chunk staging was approximately 176 MB. No BGE-M3
model was loaded and no vector index was created.

The latest validation evidence is
`output/ai_knowledge_eval/full_corpus_staging_validation_scope_corrected_20260722.json`,
SHA-256 `8f636a029626b37ea093927a4c034c1e8e226ea5e43395b4f0c85365357c7ef9`.

## Implemented controls

- `batch_ingestion.py` rechecks the validation report, manifest inventory,
  immutable hashes, UTF-8/frontmatter, filename metadata and page sequence.
- `ingest_knowledge_corpus` supports preflight, execute, idempotent resume,
  maximum-file slicing, collision detection and progress checkpoints.
- Cross-corpus collision blocks the entire execution before the first write.
- Review-required documents may enter only mechanical staging and retain
  retrieval/answer pending states.
- `validate_knowledge_corpus_staging` independently reconciles source manifest,
  versions, page/chunk counts, jobs, lifecycle, searchable state and embedding
  state.

## Audit batches

The worklist
`contracts/ai_knowledge/v1/vn100_full_corpus_audit_batches.v1.json` contains ten
batches of ten companies. All periods for a ticker stay in the same batch. Its
SHA-256 is
`6177feeb5f85e42f0da352c50fc4aa6760b1d26da3c824ba54ba4bdd3f44185c`.

Each batch remains `audit_pending` until it has:

1. primary-source/provenance review;
2. metadata and page-anchor review;
3. sampled BS/IS/CF/notes table, unit, sign and comparative-period checks;
4. reviewed retrieval judgments;
5. retrieval/citation regression with no entity/period/ACL leakage;
6. an explicit acceptance artifact.

Rights classification is not inferred from technical acceptance. Graph entity
promotion remains blocked for documents without sufficient canonical entity
metadata.

## Batch-audit result and next action

Batches 01–10 have now been processed. Artifact and source gates pass for all
293 documents: 262 are backed by hash-pinned visual evidence and 31 by direct
text-PDF sampling. There are zero missing or unresolved source records. All 582
retrieval judgments remain review candidates, all database acceptance states
remain pending and no full-corpus embedding was generated.

Curate a balanced investor-style benchmark from the 582 candidates, preserve a
document-disjoint holdout, close rights/ACL policy, then freeze retrieval
judgments before building the staging index. See
[`R2_FULL_CORPUS_BATCH_AUDIT_20260721.md`](R2_FULL_CORPUS_BATCH_AUDIT_20260721.md).
Human usefulness review remains paused until the accepted corpus, index and
answer renderer are frozen.
