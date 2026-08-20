# R2 Local Knowledge Runbook

> Status: PostgreSQL 16 local development only. No production deployment, LLM,
> embedding generation, vector column or Graph publication is enabled.

## Typed-table QA V2 local release workflow (2026-07-24)

Typed-table V2 is built locally from the audited 293-file Markdown corpus. It
does not modify raw Markdown, chunk text, chunk hashes or existing BGE-M3
vectors. The expensive embedding build is reused only because all of the
following remain identical: source content, chunk text/content hash, model ID,
model revision, dimension and preprocessing contract.

Latest accepted local candidate:

- source documents: `293`;
- typed tables: `24,288`;
- searchable tables: `23,938`;
- unresolved/fail-closed tables: `350`;
- full component suite: `239/239`;
- HTTP/SSE investor E2E: `20/20`, 0 internal errors;
- accepted claims with cell lineage and execution trace: `81`;
- request-time LLM/embedding/reranker calls: `0/0/0`;
- bundle validator: passed with 0 failures;
- deployment and production database changes: not executed.

Build an isolated local database and release bundle:

```powershell
powershell -ExecutionPolicy Bypass `
  -File scripts\build_r2_typed_table_release.ps1
```

For the disposable local E2E database only, an incremental metadata backfill is
allowed:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_r2_e2e_20260724'
python backend\manage.py materialize_typed_tables_v2 `
  --tenant-key public `
  --corpus-id vn100-r2-release-candidate-20260724-v1 `
  --export-jsonl output\ai_knowledge_release\r2_typed_table_v2\typed_tables.jsonl
```

This command writes only `typed_table_contract_v2` into chunk metadata. It
does not change `content`, `content_sha256`, embedding rows or index status.

Validate the release:

```powershell
python scripts\validate_r2_typed_table_release.py `
  --release-dir output\ai_knowledge_release\r2_typed_table_v2
```

After the component suite and E2E have passed, finalize the acceptance
artifacts before validation:

```powershell
python scripts\finalize_r2_typed_table_release.py `
  --release-dir output\ai_knowledge_release\r2_typed_table_v2 `
  --e2e-report output\ai_chat_eval\r2_typed_table_v2\<latest-report>.json `
  --tests-run 239
```

Run Chat V2 acceptance against the local E2E profile:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_chat_r2_e2e'
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_r2_e2e_20260724'
python backend\manage.py runserver 127.0.0.1:8001

python scripts\run_r2_chat_e2e_20.py `
  --typed-table-v2 `
  --output-dir output\ai_chat_eval\r2_typed_table_v2
```

Expected release artifacts:

- `release_manifest.json`;
- `source_manifest.jsonl`;
- `typed_tables.jsonl`;
- `typed_table_backfill.json`;
- `embedding_manifest.json`;
- `benchmark_report.json`;
- `e2e_report.json`;
- `e2e_source_report.json`;
- `accepted_claims.jsonl`;
- `human_review.json`;
- `validation_report.json`;
- `knowledge_r2_typed_table_v2.dump`.

The VPS must validate and import the frozen bundle. It must not parse 293
Markdown files or regenerate embeddings unless a hash/model/dimension mismatch
invalidates reuse.

## 1. Runtime boundary

- Compose file: `infra/ai-knowledge/compose.yaml`
- Django profile: `config.settings_knowledge_local`
- Local endpoint: `127.0.0.1:15433`
- Database: `tradingweb_knowledge`
- App: `backend/ai_knowledge`
- R1 `settings_chat.py` does not load `ai_knowledge`.

The image pins PostgreSQL 16 and pgvector 0.8.2. The extension is available in
the image but intentionally not installed in the database until the R2.3
embedding/index manifest decision.

## 2. Start and migrate

```powershell
docker compose -f infra/ai-knowledge/compose.yaml up -d
cd backend
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
python manage.py migrate --noinput
```

## 3. Run the persistence tests

```powershell
cd backend
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
python manage.py test ai_knowledge
```

The suite covers valid/invalid lifecycle transitions, ingestion idempotency,
failed-validation recording, retrieval-gated publication, atomic supersession
and soft-delete propagation to chunk search eligibility.

## 4. Ingest one accepted fixture

```powershell
cd backend
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
python manage.py ingest_knowledge_markdown `
  --file 'D:\Q126_25Y_24Y_vn100 audited\ACB__2026-03-31__HN__QUARTERLY.md' `
  --corpus-id vn100-r2-pilot `
  --idempotency-key acb-q1-2026-pg16-v1 `
  --fixture-registry '..\contracts\ai_knowledge\v1\vn100_pilot_fixtures.v1.json' `
  --publish
```

`--publish` fails closed unless the file has an `accepted` and `verified`
entry in the supplied fixture registry. Publication here means searchable in
the isolated R2 staging database. It does not make the version answer-eligible
or expose it through Chat.

## 5. Inspect and stop

Run retrieval with metadata filters before ranking:

```powershell
cd backend
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
python manage.py search_knowledge `
  --query 'doanh thu' `
  --corpus-id vn100-r2-pilot `
  --ticker HPG `
  --limit 5
```

Adding `--answer-eligible` currently returns zero results by design because
production rights/ACL gates have not been approved.

Run the repeatable durability drills from the repository root:

```powershell
.\scripts\test_ai_knowledge_backup_restore.ps1
.\scripts\test_ai_knowledge_migration_rollback.ps1
```

The restore drill compares document, version, chunk, searchable-chunk,
embedding-index and vector-row counts in a newly created temporary database.
The migration drill applies, rolls back to zero, verifies that no R2 tables
remain, reapplies all six tables, and then removes its strictly named temporary
database.

## 6. Stop

```powershell
docker compose -f infra/ai-knowledge/compose.yaml ps
docker compose -f infra/ai-knowledge/compose.yaml stop
```

`stop` preserves the local named volume. Do not run `down -v` unless the local
knowledge database is intentionally being destroyed.

## 7. Next implementation gate

1. Maintain the accepted pilot baseline: 8 active versions and 577 page-aware
   chunks, all retrieval-accepted and answer-pending.
2. Re-run the immutable retrieval benchmark after any chunker, normalizer or
   metadata change. The current 32-query development/holdout set is registered
   at `contracts/ai_knowledge/v1/vn100_retrieval_judgments.v1.json`.
3. The current PostgreSQL FTS baseline is recorded by:

```powershell
cd backend
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
python manage.py evaluate_knowledge_retrieval `
  '..\contracts\ai_knowledge\v1\vn100_retrieval_judgments.v1.json' `
  --output '..\output\ai_knowledge_eval\fts_baseline_20260721.json'
```

The 2026-07-21 baseline is Hit@10 0.250, MRR@10 0.113839 and nDCG@10
0.141100 overall, with zero metadata/filter leakage. It is intentionally a
diagnostic lexical floor; do not use it as a user-facing answer-quality claim.
4. Extend the implemented read port beyond lexical search only after retrieval
   judgments identify a measured gap.
5. Add rights/ACL/publication metadata before any answer-eligible promotion.
6. Start the R2.3 embedding bake-off using development only for tuning and
   holdout only for the final comparison. Keep vector publication disabled until
   the exact model/tokenizer/normalization/dimension/metric manifest is frozen.

## 8. Reproduce the R2.3 local bake-off

Use a dedicated environment and model cache outside the Chat runtime. On this
Windows workstation the evaluated paths were `D:\TRADINGWEB_R2_EMBEDDING_ENV`
and `D:\TRADINGWEB_R2_HF_CACHE`; they are local artifacts, not repository or
deployment inputs.

```powershell
python -m venv D:\TRADINGWEB_R2_EMBEDDING_ENV
& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe -m pip install `
  -r backend\requirements.txt `
  -r backend\requirements-embedding-bakeoff.txt

$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:HF_HOME='D:\TRADINGWEB_R2_HF_CACHE'

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\evaluate_r2_embeddings.py `
  --manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --model bge_m3 `
  --split development `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --output output\ai_knowledge_eval\bge_m3_development_20260721.json
```

Run `gte_multilingual_base` through the same command, then run both models with
`--split holdout` without changing the manifest. The reviewed result and
decision are recorded in
[`R2_EMBEDDING_BAKEOFF_20260721.md`](R2_EMBEDDING_BAKEOFF_20260721.md).

Do not use GTE with unpinned Transformers 5.x. The evaluated profile pins
Transformers 4.44.2. GTE also uses custom remote code; production requires
vendoring or independently locking and reviewing its transitive custom-code
dependency.

## 9. Reproduce the BGE staging index

The command below is idempotent for the same immutable index ID and manifest.
It computes in the isolated worker, then writes all vectors atomically and
leaves the generation in `staged` status. It never activates Chat serving.

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:HF_HOME='D:\TRADINGWEB_R2_HF_CACHE'
$env:HF_HUB_CACHE='D:\TRADINGWEB_R2_HF_CACHE\hub'
$env:TRANSFORMERS_OFFLINE='1'
$env:HF_HUB_OFFLINE='1'

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  backend\manage.py build_knowledge_embedding_index `
  --manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --model bge_m3 `
  --index-id vn100-bge-m3-20260721-staging-v1 `
  --tenant-key public `
  --corpus-id vn100-r2-pilot `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE
```

The reviewed build has 577 vectors and manifest SHA-256
`9595bc47098f3237fa962a4685bb6ee00f3859714e5a0c04af2de6bf5ce434cb`.
The attempted hybrid candidate is intentionally rejected and must not be
activated. See
[`R2_HYBRID_RETRIEVAL_20260721.md`](R2_HYBRID_RETRIEVAL_20260721.md).

## 10. Validate coverage and answerability

Coverage must match the retrieval-eligible database before evaluation or
promotion:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
python backend\manage.py validate_knowledge_coverage `
  contracts\ai_knowledge\v1\vn100_corpus_coverage.v1.json
```

Reproduce the deterministic policy evaluation:

```powershell
python scripts\evaluate_r2_answerability.py `
  --coverage contracts\ai_knowledge\v1\vn100_corpus_coverage.v1.json `
  --judgments contracts\ai_knowledge\v1\vn100_answerability_judgments.v1.json `
  --split development `
  --output output\ai_knowledge_eval\answerability_development_20260721.json

python scripts\evaluate_r2_answerability.py `
  --coverage contracts\ai_knowledge\v1\vn100_corpus_coverage.v1.json `
  --judgments contracts\ai_knowledge\v1\vn100_answerability_judgments.v1.json `
  --split holdout `
  --output output\ai_knowledge_eval\answerability_holdout_20260721.json
```

The reviewed result is 16/16 development and 8/8 holdout with hard-zero pass.
This does not activate R2 or replace the within-scope retrieval-confidence
gate.

## 11. Reproduce the rejected reranker candidate

The model and custom-code revisions are pinned in
`contracts/ai_knowledge/v1/reranker_bakeoff.v1.json`. Run development only;
the candidate already failed and must not consume a holdout:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:HF_HOME='D:\TRADINGWEB_R2_HF_CACHE'
$env:HF_HUB_CACHE='D:\TRADINGWEB_R2_HF_CACHE\hub'
$env:TRANSFORMERS_OFFLINE='1'
$env:HF_HUB_OFFLINE='1'

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\evaluate_r2_reranker.py `
  --manifest contracts\ai_knowledge\v1\reranker_bakeoff.v1.json `
  --split development `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --output output\ai_knowledge_eval\gte_reranker_development_20260721.json
```

The reviewed result rejects the configuration; see
[`R2_RERANKER_BAKEOFF_20260721.md`](R2_RERANKER_BAKEOFF_20260721.md).

## 12. Validate within-scope insufficient evidence

This is a source-audit and contract test. It does not load BGE, execute
retrieval or activate any index:

```powershell
python scripts\evaluate_r2_evidence_sufficiency.py `
  --judgments contracts\ai_knowledge\v1\vn100_insufficient_evidence_judgments.v1.json `
  --coverage contracts\ai_knowledge\v1\vn100_corpus_coverage.v1.json `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --output output\ai_knowledge_eval\evidence_sufficiency_development_20260721.json
```

The reviewed result is 10/10 with zero false `sufficient`. The source root is a
local audit input and is not a production storage contract. See
[`R2_RETRIEVAL_TRACE_EVIDENCE_GATE_20260721.md`](R2_RETRIEVAL_TRACE_EVIDENCE_GATE_20260721.md).

## 13. Validate the frozen fusion-v2 candidate

The candidate is frozen in
`contracts/ai_knowledge/v1/hybrid_retrieval_candidate.v2.json`. Validate its
development reproduction and untouched-holdout seal before building or
querying the isolated holdout index:

```powershell
& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\validate_r2_fusion_candidate.py `
  --candidate contracts\ai_knowledge\v1\hybrid_retrieval_candidate.v2.json

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\validate_r2_holdout_reservation.py `
  --reservation contracts\ai_knowledge\v1\vn100_retrieval_holdout_v2_reservation.v1.json `
  --judgments contracts\ai_knowledge\v1\vn100_retrieval_holdout_v2_judgments.v1.json `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --output output\ai_knowledge_eval\holdout_v2_reservation_validation_20260721.json
```

The holdout is an isolated corpus named `vn100-r2-holdout-v2`; it contains 222
chunks and must not be merged into the development corpus. Build the index in a
separate worker using the same pinned BGE-M3 manifest:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:HF_HOME='D:\TRADINGWEB_R2_HF_CACHE'
$env:HF_HUB_CACHE='D:\TRADINGWEB_R2_HF_CACHE\hub'
$env:TRANSFORMERS_OFFLINE='1'
$env:HF_HUB_OFFLINE='1'

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  backend\manage.py build_knowledge_embedding_index `
  --manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --model bge_m3 `
  --index-id vn100-bge-m3-holdout-v2-20260721-staging-v1 `
  --tenant-key public `
  --corpus-id vn100-r2-holdout-v2 `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE
```

After confirming a staged count of 222/222, open the holdout exactly once:

```powershell
& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\evaluate_r2_frozen_candidate.py `
  --candidate contracts\ai_knowledge\v1\hybrid_retrieval_candidate.v2.json `
  --embedding-manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --judgments contracts\ai_knowledge\v1\vn100_retrieval_holdout_v2_judgments.v1.json `
  --index-id vn100-bge-m3-holdout-v2-20260721-staging-v1 `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --output output\ai_knowledge_eval\fusion_v2_holdout_v2_20260721.json
```

The evaluator refuses to overwrite an existing output. Do not delete that
output to rerun the holdout. A failed gate rejects the candidate; it is not a
signal to tune against the same holdout. See
[`R2_FUSION_V2_HOLDOUT_20260721.md`](R2_FUSION_V2_HOLDOUT_20260721.md).

## 14. Evaluate the R2.5 exact-extract citation verifier

This evaluation is model-free and does not execute retrieval. It loads only
declared active development chunks and verifies exact quote/offset binding:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\evaluate_r2_claim_citations.py `
  --judgments contracts\ai_knowledge\v1\vn100_claim_citation_judgments.v1.json `
  --output output\ai_knowledge_eval\claim_citation_development_20260721.json
```

The reviewed result is 12/12 with citation precision/completeness 1.0 and zero
false verification, fabricated quote or scope violation. This is an isolated
verifier gate, not an end-to-end document-answer result. See
[`R2_CLAIM_CITATION_VERIFIER_20260721.md`](R2_CLAIM_CITATION_VERIFIER_20260721.md).

Run the frozen retrieval-to-citation development path separately:

```powershell
$env:HF_HOME='D:\TRADINGWEB_R2_HF_CACHE'
$env:HF_HUB_CACHE='D:\TRADINGWEB_R2_HF_CACHE\hub'
$env:TRANSFORMERS_OFFLINE='1'
$env:HF_HUB_OFFLINE='1'

& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\evaluate_r2_retrieval_to_citation.py `
  --candidate contracts\ai_knowledge\v1\hybrid_retrieval_candidate.v2.json `
  --embedding-manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --judgments contracts\ai_knowledge\v1\vn100_claim_citation_judgments.v1.json `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --output output\ai_knowledge_eval\retrieval_to_citation_development_20260721.json
```

This path passed 12/12 with retrieval support recall and citation
precision/completeness 1.0. It remains development evidence and must not be
presented as an untouched citation holdout.

## 15. Claim/citation holdout v1

The sealed CTG/FRT/DPM holdout is registered in
`contracts/ai_knowledge/v1/claim_citation_candidate.v1.json`. It used the
isolated corpus `vn100-r2-claim-citation-holdout-v1` and a 184-vector BGE-M3
index. The one-shot output already exists and must not be deleted or rerun:

```text
output/ai_knowledge_eval/claim_citation_holdout_v1_20260721.json
SHA-256: 42ceaebec3dd969c02a6741e4f9de696d0b10e4b0b7bd87f6274450677edcc56
```

Validate the consumed ledger without executing retrieval:

```powershell
& D:\TRADINGWEB_R2_EMBEDDING_ENV\Scripts\python.exe `
  scripts\validate_r2_claim_citation_candidate.py `
  --candidate contracts\ai_knowledge\v1\claim_citation_candidate.v1.json
```

The reviewed result passed 12/12 with support recall and citation
precision/completeness 1.0, plus hard-zero false verification, fabricated
quote, scope violation and citation-page mismatch. See
[`R2_CLAIM_CITATION_HOLDOUT_20260721.md`](R2_CLAIM_CITATION_HOLDOUT_20260721.md).

## 16. Evaluate the R2.5 safe source-link and ACL gate

This is a deterministic policy test. It does not load an embedding model, open
the consumed holdout, serve a source file or change any acceptance state:

```powershell
$env:PYTHONUTF8='1'

python scripts\evaluate_r2_source_links.py `
  --policy contracts\ai_knowledge\v1\vn100_source_publication_policy.v1.json `
  --judgments contracts\ai_knowledge\v1\source_link_policy_judgments.v1.json `
  --output output\ai_knowledge_eval\source_link_acl_gate_20260721.json

python scripts\validate_r2_claim_citation_candidate.py `
  --candidate contracts\ai_knowledge\v1\claim_citation_candidate.v1.json
```

Expected result: 8/8 synthetic policy cases pass; all 14 current active
documents fail closed; available real source links = 0; path leakage = 0. This
is the correct pre-approval result because both source rights and
`answer_acceptance` are pending. Do not edit the registry to `approved` merely
to make a link appear. See
[`R2_SOURCE_LINK_ACL_GATE_20260721.md`](R2_SOURCE_LINK_ACL_GATE_20260721.md).

## 17. Evaluate human-usefulness review readiness

This command validates the versioned review population and aggregates only
labels actually supplied by human reviewers. It never calls an LLM and never
updates `answer_acceptance`:

```powershell
$env:PYTHONUTF8='1'

python scripts\evaluate_r2_human_usefulness.py `
  --review contracts\ai_knowledge\v1\vn100_human_usefulness_review.v1.json `
  --output output\ai_knowledge_eval\human_usefulness_readiness_20260721.json
```

The current expected status is `awaiting_response_artifacts`, with 20 planned
cases and zero completed cases. `--require-pass` is reserved for the release
gate and must exit non-zero until response artifacts, Product thresholds, two
independent reviews per case and adjudication are complete.

Do not copy reviewer IDs/labels, reveal the candidate slot to reviewers or
change database acceptance merely to make this evaluator pass. See
[`R2_HUMAN_USEFULNESS_GATE_20260721.md`](R2_HUMAN_USEFULNESS_GATE_20260721.md).

## 18. Preflight and mechanically stage the full corpus

Keep evaluation pilot/holdout data in `tradingweb_knowledge`. The full corpus
uses a separate local database because immutable version IDs already exist in
several isolated evaluation corpora:

```powershell
docker exec ai-knowledge-postgres-1 createdb `
  -U tradingweb_knowledge tradingweb_knowledge_full_staging

$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_full_staging'
$env:PYTHONUTF8='1'

python backend\manage.py migrate `
  --settings=config.settings_knowledge_local --noinput

python backend\manage.py ingest_knowledge_corpus `
  --settings=config.settings_knowledge_local `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --corpus-id vn100-r2-full-staging-20260721-v1 `
  --tenant-key public `
  --allow-review-required `
  --report output\ai_knowledge_eval\full_corpus_preflight_isolated_db_20260721.json
```

Only after preflight reports zero collision, add `--execute` and write to
`full_corpus_staging_20260721.json`. The command is idempotent and checkpoints
its report every 20 documents. `--allow-review-required` means mechanical
staging only; it does not grant retrieval or answer acceptance.

Validate the completed database independently:

```powershell
python backend\manage.py validate_knowledge_corpus_staging `
  --settings=config.settings_knowledge_local `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --corpus-id vn100-r2-full-staging-20260721-v1 `
  --tenant-key public `
  --output output\ai_knowledge_eval\full_corpus_staging_validation_20260721.json
```

Expected current result after the 2026-07-22 scope reconciliation: 293 current
staged versions plus 3 inactive historical versions marked `superseded`, 21,220
current chunks, zero active/searchable current versions, zero embeddings, zero
failed/unfinished jobs, and all current retrieval/answer states pending. A
manifest-declared replacement may supersede only an inactive staged version
with the same ticker, period and report type; replacing a published version must
use the separate atomic publish workflow. The local database occupied about
176 MB before vector generation.

Create or reproduce the ten-company audit worklist with:

```powershell
python scripts\plan_r2_corpus_batches.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --corpus-id vn100-r2-full-staging-20260721-v1 `
  --companies-per-batch 10 `
  --output contracts\ai_knowledge\v1\vn100_full_corpus_audit_batches.v1.json
```

Do not embed or publish the full corpus until each accepted batch has source,
table/unit/sign, retrieval/citation and regression evidence. Rights approval
and answer acceptance remain separate gates.

## 19. Audit and validate all full-corpus batches

Build a read-only PDF inventory, audit every batch and validate the resulting
evidence. These commands do not update database acceptance or generate an
embedding index:

```powershell
rg --files D:\ -g '*.pdf' -g '*.PDF' > tmp\vn100_pdf_inventory.txt

$env:PYTHONUTF8='1'
python scripts\audit_r2_corpus_batches.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --batch-plan contracts\ai_knowledge\v1\vn100_full_corpus_audit_batches.v1.json `
  --pdf-inventory tmp\vn100_pdf_inventory.txt `
  --source-decisions contracts\ai_knowledge\v1\vn100_source_manual_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch02_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch03_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch04_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch05_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch06_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch07_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch08_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch09_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_batch10a_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_final_image_visual_source_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_downloaded_source_visual_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_text_source_visual_decisions.v1.json `
  --visual-source-decisions contracts\ai_knowledge\v1\vn100_final_acquired_visual_source_decisions.v1.json `
  --output-dir output\ai_knowledge_eval\vn100_full_corpus_audit_20260721 `
  --sample-pages 5

python scripts\reconcile_r2_missing_sources.py `
  --audit-dir output\ai_knowledge_eval\vn100_full_corpus_audit_20260721 `
  --pdf-inventory tmp\vn100_pdf_inventory.txt `
  --manual-decisions contracts\ai_knowledge\v1\vn100_missing_source_manual_decisions.v1.json `
  --output output\ai_knowledge_eval\vn100_full_corpus_audit_20260721\missing_source_reconciliation.json

python scripts\validate_r2_corpus_batch_audits.py `
  --batch-plan contracts\ai_knowledge\v1\vn100_full_corpus_audit_batches.v1.json `
  --audit-dir output\ai_knowledge_eval\vn100_full_corpus_audit_20260721 `
  --visual-evidence output\ai_knowledge_eval\vn100_full_corpus_audit_20260721\visual_review_evidence.json `
  --missing-source-reconciliation output\ai_knowledge_eval\vn100_full_corpus_audit_20260721\missing_source_reconciliation.json `
  --output output\ai_knowledge_eval\vn100_full_corpus_audit_20260721\audit_validation.json
```

Expected current result: `artifact_gate_passed=true`,
`acceptance_ready=true`, 293 source-ready documents, 582 candidate judgments,
10 visual-reviewed batches, zero unresolved sources and zero acceptance
promotions. The visual-evidence file is a
review record and must not be regenerated as if a human/visual inspection had
occurred. Full findings and blockers are recorded in
[`R2_FULL_CORPUS_BATCH_AUDIT_20260721.md`](R2_FULL_CORPUS_BATCH_AUDIT_20260721.md).

The current ledger has zero missing documents. Earlier NAB/VIB same-period and
same-page-count files remain explicitly rejected after
visual review because they are separate statements while the Markdown versions
are consolidated.

## 20. Prepare full-corpus retrieval judgment review packets

Convert the raw source-backed heading candidates into fail-closed reviewer
packets. This command does not approve labels or update database acceptance:

```powershell
$env:PYTHONUTF8='1'
python scripts\prepare_r2_retrieval_judgment_review.py `
  --candidate-dir output\ai_knowledge_eval\vn100_full_corpus_audit_20260721 `
  --output-dir output\ai_knowledge_eval\vn100_retrieval_judgment_review_20260722 `
  --holdout-ticker-count 20

python scripts\validate_r2_retrieval_judgment_review.py `
  --review-dir output\ai_knowledge_eval\vn100_retrieval_judgment_review_20260722 `
  --audit-dir output\ai_knowledge_eval\vn100_full_corpus_audit_20260721 `
  --output output\ai_knowledge_eval\vn100_retrieval_judgment_review_20260722\review_validation.json
```

Expected frozen draft: 582 candidates across 100 tickers and 10 packets;
462 development and 120 holdout candidates with ticker-disjoint assignment.
The quality preflight identifies 277 generic or overly broad financial-note
titles that require rewriting. Every row remains `pending`, requires two
independent reviews, page reconfirmation and disagreement adjudication. The
holdout ticker list must not be used for retrieval tuning.

## 21. Generate the deterministic curation draft (review aid only)

After the review packets are frozen, generate a source-page-backed draft to
help reviewers rewrite investor-style questions. This is not an LLM answer,
does not infer financial facts, and never changes `review`, `adjudication`,
retrieval acceptance or answer acceptance:

```powershell
$env:PYTHONUTF8='1'
python scripts\draft_r2_retrieval_judgment_curation.py `
  --review-dir output\ai_knowledge_eval\vn100_retrieval_judgment_review_20260722 `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --output-dir output\ai_knowledge_eval\vn100_retrieval_judgment_ai_draft_20260722

python scripts\validate_r2_retrieval_judgment_ai_draft.py `
  --draft-dir output\ai_knowledge_eval\vn100_retrieval_judgment_ai_draft_20260722 `
  --review-dir output\ai_knowledge_eval\vn100_retrieval_judgment_review_20260722 `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --output output\ai_knowledge_eval\vn100_retrieval_judgment_ai_draft_20260722\ai_draft_validation.json
```

Current local result (2026-07-22): 582 candidates, 430 proposed rewrites and
152 proposed rejects; all 430 proposed questions are unique, page hashes and
manifest provenance validate, and `artifact_gate_passed=true`. This is only a
curation accelerator. Human reviewers must confirm or edit each row, then an
independent adjudicator resolves disagreement before any retrieval benchmark
is promoted. The draft uses deterministic heading/page classification and is
intentionally not a substitute for an embedding model or a graph extractor.

## 22. Create blind independent reviewer assignments

Do not send the curation draft directly to reviewers: its proposed rewrite can
anchor the label, and the development/holdout split must remain hidden. Create
two identical but independent assignment sets instead:

```powershell
$env:PYTHONUTF8='1'
python scripts\prepare_r2_blind_reviewer_assignments.py `
  --draft-dir output\ai_knowledge_eval\vn100_retrieval_judgment_ai_draft_20260722 `
  --output-dir output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722

python scripts\validate_r2_blind_reviewer_assignments.py `
  --assignment-dir output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722 `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\blind_review_validation.json
```

The 2026-07-22 local artifact contains 582 rows for each of two reviewer
roles. It hides the benchmark split and AI proposal, preserves source file,
document version, page, PDF hash and page-content hash, and requires all review
fields to start as `pending`. The validator passes with zero leakage or
immutable-payload mismatches. Reviewers should work independently, then an
adjudicator may compare the two completed sets; no comparison or promotion is
allowed while either reviewer is incomplete.

Before handoff, freeze the 20 packet files and the allowed mutation surface:

```powershell
python scripts\generate_r2_review_handoff_manifest.py `
  --assignment-dir output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722 `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\review_handoff_manifest.json
```

Use `REVIEWER_GUIDE.md` in the assignment directory as the reviewer contract.
The post-review evaluator recomputes every embedded immutable-payload hash, so
changes to query identity, filters or source evidence fail closed even if a
packet was otherwise completed.

## 23. Compare completed reviews and open adjudication

After the two reviewers return their packets, set a distinct `reviewer_id` in
each role directory and run the fail-closed evaluator:

```powershell
$env:PYTHONUTF8='1'
python scripts\evaluate_r2_independent_retrieval_reviews.py `
  --assignment-dir output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722 `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\independent_review_status.json
```

The current status is intentionally `awaiting_independent_reviews` with 582
rows pending for each reviewer. Once both sets are complete, the evaluator
reports agreements and disagreements but still leaves every disagreement for
an independent adjudicator. No script in this workflow promotes retrieval or
answer acceptance automatically.

## 24. Run the isolated simulation retrieval bake-off

The simulation preview must use a separate local database. Never enable its
versions in the source staging or production database. Validate the BGE index
while it is building and require full readiness before evaluation:

```powershell
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_simulation_eval'
$env:PYTHONUTF8='1'

python scripts\validate_r2_simulation_embedding_index.py `
  --dataset output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_benchmark_preview.json `
  --index-id vn100-bge-m3-20260722-simulation-eval-v1 `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulation_index_validation_ready.json `
  --require-ready
```

Only after the validator reports 20,099/20,099 vectors, zero hash failures and
`index_status=staged`, run development dense and hybrid evaluation. The query
model must use the same pinned BGE-M3 manifest and local cache as the document
index:

```powershell
$env:HF_HOME='D:\TRADINGWEB_R2_HF_CACHE'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'

python scripts\evaluate_r2_simulation_preview_retrieval.py `
  --dataset output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_benchmark_preview.json `
  --embedding-manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --index-id vn100-bge-m3-20260722-simulation-eval-v1 `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --mode dense --split development `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_preview_dense_development.json

python scripts\evaluate_r2_simulation_preview_retrieval.py `
  --dataset output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_benchmark_preview.json `
  --embedding-manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --index-id vn100-bge-m3-20260722-simulation-eval-v1 `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --mode hybrid --split development `
  --lexical-weight 0.5 --vector-weight 1.0 --rrf-k 60 --channel-limit 20 `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_preview_hybrid_development.json

# Development-only route-aware alias experiment; keep this separate from the
# frozen baseline report until the query policy is reviewed.
python scripts\evaluate_r2_simulation_preview_retrieval.py `
  --dataset output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_benchmark_preview.json `
  --embedding-manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --index-id vn100-bge-m3-20260722-simulation-eval-v1 `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --mode hybrid --split development `
  --lexical-weight 0.5 --vector-weight 1.0 --rrf-k 60 --channel-limit 20 `
  --route-aware-aliases `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_preview_hybrid_development_route_aliases.json

python scripts\materialize_r2_simulation_candidate_pack.py `
  --dataset output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_benchmark_preview.json `
  --embedding-manifest contracts\ai_knowledge\v1\embedding_bakeoff.v1.json `
  --index-id vn100-bge-m3-20260722-simulation-eval-v1 `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --split development --channel-limit 30 --route-aware-aliases `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_hybrid_top30_route_alias_candidate_pack.json

# CPU smoke only; max-queries/max-rerank-k are mandatory for local hardware.
python scripts\evaluate_r2_candidate_pack_reranker.py `
  --candidate-pack output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_hybrid_top30_route_alias_candidate_pack.json `
  --manifest contracts\ai_knowledge\v1\bge_reranker_experiment.v1.json `
  --cache-dir D:\TRADINGWEB_R2_HF_CACHE `
  --max-queries 32 --max-rerank-k 6 `
  --output output\ai_knowledge_eval\vn100_blind_reviewer_assignments_20260722\simulated_hybrid_top30_route_alias_bge_reranker_smoke32_k6.json
```

Compare both against the normalized FTS development report with
`compare_r2_simulation_retrieval_reports.py`. Holdout execution is blocked by
default and requires the explicit `--allow-holdout` switch after configuration
freeze. All resulting reports remain `simulation_only` and cannot promote a
model or release decision.

## 25. Build and inspect the page-table/v2 shadow panel

Generate the deterministic human-review packet and draft benchmark. This does
not create human labels and does not evaluate the sealed holdout:

```powershell
python scripts\build_r2_note_table_review_and_benchmark.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited'

python scripts\evaluate_r2_note_table_shadow.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --benchmark output\ai_knowledge_eval\r2_note_table_v2\note_table_retrieval_benchmark_draft.v1.json `
  --output output\ai_knowledge_eval\r2_note_table_v2\note_table_shadow_development_eval.v1.json
```

Materialize the 12-document panel only inside an isolated evaluation database:

```powershell
$env:DJANGO_SETTINGS_MODULE='config.settings_knowledge_local'
$env:KNOWLEDGE_POSTGRES_DB='tradingweb_knowledge_note_table_eval'

python backend\manage.py migrate --noinput
python backend\manage.py stage_knowledge_shadow_panel `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --benchmark output\ai_knowledge_eval\r2_note_table_v2\note_table_retrieval_benchmark_draft.v1.json `
  --corpus-id vn100-r2-note-table-shadow-v2 `
  --report output\ai_knowledge_eval\r2_note_table_v2\shadow_panel_stage.v1.json

python backend\manage.py enable_simulated_retrieval_corpus `
  output\ai_knowledge_eval\r2_note_table_v2\note_table_retrieval_benchmark_draft.v1.json `
  --execute `
  --output output\ai_knowledge_eval\r2_note_table_v2\shadow_panel_enable.v1.json
```

The enable command rejects database names that do not contain `eval`,
`evaluation` or `simulation`; `answer_acceptance` remains pending. Do not build
the table-child dense generation, open holdout or run full-corpus re-index
until the independent table review and automated hard gates have passed.

Prepare two blinded assignment sets and validate their current status:

```powershell
python scripts\build_r2_note_table_blind_review_packets.py `
  --review-packet output\ai_knowledge_eval\r2_note_table_v2\note_table_human_review_packet.v1.json `
  --output-dir output\ai_knowledge_eval\r2_note_table_v2\blind_review_assignments

python scripts\evaluate_r2_note_table_independent_reviews.py `
  --assignment-dir output\ai_knowledge_eval\r2_note_table_v2\blind_review_assignments `
  --output output\ai_knowledge_eval\r2_note_table_v2\blind_review_assignments\independent_review_status.json `
  --adjudication-output output\ai_knowledge_eval\r2_note_table_v2\blind_review_assignments\adjudication_packet.json
```

`reviewer_a` and `reviewer_b` must be different people. They must not see each
other's packets. Only the nested `review` object may change; immutable hashes
are recomputed before comparison. The current generated status is
`awaiting_independent_reviews` with 300/300 cases pending for both roles.

## 26. Build and evaluate financial cell evidence

This is development-only and must not read the sealed holdout:

```powershell
python scripts\build_r2_cell_evidence_benchmark.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --output-dir output\ai_knowledge_eval\r2_cell_evidence_v1

python scripts\evaluate_r2_cell_evidence.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --benchmark output\ai_knowledge_eval\r2_cell_evidence_v1\financial_cell_benchmark_draft.v1.json `
  --output output\ai_knowledge_eval\r2_cell_evidence_v1\financial_cell_development_eval.v1.json
```

The builder also creates two independent review assignments under
`output\ai_knowledge_eval\r2_cell_evidence_v1\independent_reviews`. Reviewers
may only edit each case's `review` object. Do not open the 60-case holdout,
build the production dense generation or connect this selector to Chat serving
until independent review, adjudication and configuration freeze are complete.

Validate the two assignments and generate an adjudication packet:

```powershell
python scripts\evaluate_r2_cell_independent_reviews.py `
  --assignment-dir output\ai_knowledge_eval\r2_cell_evidence_v1\independent_reviews `
  --output output\ai_knowledge_eval\r2_cell_evidence_v1\independent_reviews\review_status.v1.json `
  --adjudication-output output\ai_knowledge_eval\r2_cell_evidence_v1\independent_reviews\adjudication.v1.json
```
