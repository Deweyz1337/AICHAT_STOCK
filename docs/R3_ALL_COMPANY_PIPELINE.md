# R3 all-company pipeline

`scripts/orchestrate_r3_all_company.py` is the local, deterministic entry point for the 401-company R3 workflow. It uses the evaluation database only, performs no B.AI or network calls, and defaults to a read-only run.

## Dry run and resume

Run each attempt into a new directory; the command refuses to overwrite `pipeline.json` or `journal.json`.

```powershell
D:\VSCode\AICHAT_STOCK\.venv\Scripts\python.exe scripts\orchestrate_r3_all_company.py `
  --settings-module config.settings_chat_r2_e2e `
  --output-dir output\ai_chat_eval\r3_all_company_pipeline\dryrun_20260909T160000Z
```

The pipeline discovers the current 401-company inventory, refreshes readiness/release state, runs the local proposer when its content-addressed result is not reusable, builds the review queue, and writes `pipeline.json`, `pipeline.md`, `journal.json`, and generated proposal evidence. A later run can reuse the proposal stage while still refreshing mutable release/workflow state:

```powershell
D:\VSCode\AICHAT_STOCK\.venv\Scripts\python.exe scripts\orchestrate_r3_all_company.py `
  --resume-from output\ai_chat_eval\r3_all_company_pipeline\dryrun_20260909T160000Z\pipeline.json `
  --output-dir output\ai_chat_eval\r3_all_company_pipeline\resume_20260909T161000Z
```

The report keeps completeness/review status separate from candidate-level eligible and active-release subsets. A company with pending review can therefore have a valid published subset without being reported as fully ready.

## Guarded mutation boundaries

The exact candidate/coverage selection for a publish review comes from the existing read-only management-command preview; no ad-hoc Python is required. Choose the release id under review and write the command's JSON result to a new preview file:

```powershell
D:\VSCode\AICHAT_STOCK\.venv\Scripts\python.exe backend\manage.py `
  --settings=config.settings_chat_r2_e2e publish_graph_release `
  --release-id r3-reviewed-20260909 `
  --corpus-id vn-financial-reports-r2-combined-wave2-20260813-v3 `
  --tenant-key public --all-eligible `
  > output\ai_chat_eval\r3_all_company_pipeline\release_preview_20260909.json
Get-FileHash output\ai_chat_eval\r3_all_company_pipeline\release_preview_20260909.json -Algorithm SHA256
```

Omitting `--activate` makes this existing command read-only. The reviewer records that preview path and its SHA-256 in the reviewed manifest's `publish.selection.preview_path` and `preview_sha256`; the pipeline then re-builds the selection and requires the current candidate ids, coverage ids, tickers, and source snapshot to match that pinned preview before any activation transaction. The manifest itself must still carry its canonical `manifest_sha256`; an invalid or stale manifest is rejected before the pipeline creates output or runs proposal work.

Apply is a separate invocation and requires a reviewed, hash-pinned manifest plus explicit confirmation:

```powershell
D:\VSCode\AICHAT_STOCK\.venv\Scripts\python.exe scripts\orchestrate_r3_all_company.py `
  --reviewed-manifest evaluation\graph\r3_reviewed_mutation_manifest.json `
  --apply --confirm-apply `
  --output-dir output\ai_chat_eval\r3_all_company_pipeline\apply_20260909T170000Z
```

Publish is a separate, later invocation. Its manifest must include an approved `publish` section with a release id and exact `selection.selection_fingerprint`, `candidate_ids`, `coverage_ids`, and `tickers` produced by an inspected preview. Activation additionally requires `--confirm-publish`:

```powershell
D:\VSCode\AICHAT_STOCK\.venv\Scripts\python.exe scripts\orchestrate_r3_all_company.py `
  --reviewed-manifest evaluation\graph\r3_reviewed_mutation_manifest.json `
  --publish --confirm-publish `
  --output-dir output\ai_chat_eval\r3_all_company_pipeline\publish_20260909T180000Z
```

The manifest has schema `ai-knowledge-r3-reviewed-mutation-manifest/v1`, requires `reviewed: true`, `approved: true` for every action, and a canonical `manifest_sha256` over the manifest with that field omitted. The pipeline never treats proposer counts, names, or draft status as approval and never automatically approves or deletes data.
