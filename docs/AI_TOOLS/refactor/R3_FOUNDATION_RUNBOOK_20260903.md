# R3.0 foundation runbook

Status: local/offline staging only. These commands do not enable R3 in Chat and
do not publish a graph release.

## Local profile

```powershell
$env:DJANGO_SETTINGS_MODULE = "config.settings_chat_r2_e2e"
$env:KNOWLEDGE_POSTGRES_HOST = "127.0.0.1"
$env:KNOWLEDGE_POSTGRES_PORT = "15434"
$env:KNOWLEDGE_POSTGRES_DB = "tradingweb_knowledge_r2_evaluation_1103_20260829"
$env:KNOWLEDGE_POSTGRES_USER = "tradingweb_knowledge"
$env:KNOWLEDGE_POSTGRES_PASSWORD = "local-knowledge-only"
$env:AI_KNOWLEDGE_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
```

This profile maps `default` and `knowledge` to the same physical PostgreSQL
database while the database router owns `ai_knowledge` migrations on the
`knowledge` alias. Always pass `--database=knowledge` for its migrations. A
plain `migrate` can record a migration on the wrong alias while the router skips
the table operation.

## Apply and verify schema

```powershell
.\.venv\Scripts\python.exe backend\manage.py migrate ai_knowledge `
  --database=knowledge --noinput

.\.venv\Scripts\python.exe backend\manage.py check --database=knowledge
.\.venv\Scripts\python.exe backend\manage.py makemigrations ai_knowledge `
  --check --dry-run
```

## Read-only corpus audit

```powershell
.\.venv\Scripts\python.exe backend\manage.py audit_r3_foundation `
  --corpus-id $env:AI_KNOWLEDGE_CORPUS_ID `
  --output docs\AI_TOOLS\refactor\artifacts\r3_foundation_snapshot_20260903.json `
  --strict
```

`--strict` fails on core R1/R2 integrity defects. Identity warnings are reported
as graph blockers and do not unpublish an otherwise valid R2 document.

## Extract relation candidates

Dry-run is the default:

```powershell
.\.venv\Scripts\python.exe backend\manage.py stage_graph_candidates `
  --corpus-id $env:AI_KNOWLEDGE_CORPUS_ID --ticker FPT
```

Persist only pending staging records:

```powershell
.\.venv\Scripts\python.exe backend\manage.py stage_graph_candidates `
  --corpus-id $env:AI_KNOWLEDGE_CORPUS_ID --ticker FPT --persist
```

The command is idempotent for the same document version, predicate and object.
It never publishes an edge and always reports `chat_serving_enabled: false`.
Extractor `financial-relations-table/v2` also recognizes title-case bold section
boundaries and splits aligned `<br>` name/role columns. Mismatched columns fail
closed instead of creating a combined fake person entity.

Repeated staging preserves a reviewed `COMPLETE` coverage row. If a new
extractor result changes its cardinality, the command aborts the transaction
with `reviewed coverage drift detected`; reconcile and review that relation set
before restaging. It never silently downgrades a terminal coverage decision.

## Review staging records

Entity identity must be reviewed before a relation can become eligible:

```powershell
.\.venv\Scripts\python.exe backend\manage.py review_graph_entity `
  <entity-id> accepted --reviewer <reviewer-id> `
  --reason-code verified_authority --reason "Verified against authority artifact" `
  --artifact <graph-gate-review.json>
```

Then review a relation candidate:

```powershell
.\.venv\Scripts\python.exe backend\manage.py review_graph_candidate `
  <candidate-id> accepted --reviewer <reviewer-id> `
  --reason-code verified_relation --reason "Relation and evidence span verified" `
  --artifact <graph-gate-review.json>
```

Every artifact must use `ai-knowledge-graph-gate-review/v1` and exactly match
the command's gate, target, decision, reviewer and reason. The command hashes
the artifact; callers do not supply a trusted hash.

Record the official source publication/known-as-of decision separately:

```powershell
.\.venv\Scripts\python.exe backend\manage.py review_graph_source_gate `
  <version-id> temporal accepted --reviewer <reviewer-id> `
  --reason-code official_publication_date --reason "Verified official publication date" `
  --artifact <temporal-review.json>
```

An accepted temporal artifact requires a timezone-aware
`official_known_as_of`. Record rights through the same command with gate
`rights`; an accepted rights artifact requires an approved `access_policy_key`.

Review exhaustive roster/list completeness only after every extracted row has
been checked:

```powershell
.\.venv\Scripts\python.exe backend\manage.py review_graph_coverage `
  <coverage-id> accepted --reviewer <reviewer-id> `
  --reason-code roster_verified --reason "Verified complete roster" `
  --artifact <completeness-review.json>
```

The accepted artifact's `expected_cardinality` must equal the staged extracted
cardinality. None of these reviews bypass source lifecycle, R2 answer
acceptance or entity/relation review gates.

## Diversified data-gate pilot

The versioned pilot manifest contains 15 companies across different business
buckets:

```powershell
.\.venv\Scripts\python.exe backend\manage.py stage_graph_pilot `
  --manifest evaluation\graph\r3_pilot_20260903.json --persist `
  --output docs\AI_TOOLS\refactor\artifacts\r3_pilot_staging_20260903.json

.\.venv\Scripts\python.exe backend\manage.py audit_graph_pilot_gates `
  --manifest evaluation\graph\r3_pilot_20260903.json `
  --output docs\AI_TOOLS\refactor\artifacts\r3_pilot_gate_audit_20260903.json
```

Non-strict pilot staging continues past a ticker with no extractable source and
records it under `extraction_errors`. Add `--strict` in CI/release gating when
any per-ticker extraction error must fail the wave.

Use `--strict` on the audit only as a release gate. It is expected to fail
while any identity, temporal, rights, relation or completeness target remains
unreviewed.

## Reconcile a revoked or superseded source

Preview first, then apply if the source is no longer answer-eligible:

```powershell
.\.venv\Scripts\python.exe backend\manage.py reconcile_graph_source `
  <version-id> --actor <actor-id> --reason source_superseded

.\.venv\Scripts\python.exe backend\manage.py reconcile_graph_source `
  <version-id> --actor <actor-id> --reason source_superseded --apply
```

Apply appends correction history, makes candidates ineligible, tombstones
published relations and revokes evidence references. It never deletes audit
history.

## Test gates

```powershell
.\.venv\Scripts\python.exe backend\manage.py test ai_chat ai_knowledge `
  --settings=config.test_sqlite_settings --noinput

.\.venv\Scripts\python.exe backend\manage.py test `
  ai_knowledge.tests_graph_foundation `
  ai_knowledge.tests_graph_models `
  ai_knowledge.tests_graph_migrations `
  ai_knowledge.tests_graph_reconciliation `
  --settings=config.settings_graph_test --noinput

.\.venv\Scripts\python.exe scripts\validate_ai_chat_contracts.py
```

The PostgreSQL graph suite creates and destroys a disposable test database. It
must not be pointed at a production database.

## Conditions before P1 publication work

Do not add a graph-publish command or R3 Chat route until all of these are true:

1. issuer/person/organization identities have accepted authority-backed review;
2. source `known_as_of` is official and typed;
3. source rights/access policy is approved for every supporting chunk;
4. relation candidates and exhaustive relation-set completeness are reviewed;
5. a diversified graph holdout and immutable release/rollback workflow exist.

## Corpus-oriented release publication

Do not create one graph release per ticker. A release is one immutable,
evidence-bound snapshot for all eligible relation sets in the selected corpus
wave. Preview the diversified wave first:

```powershell
.\.venv\Scripts\python.exe backend\manage.py publish_graph_release `
  --release-id r3-corpus-wave1-YYYYMMDD-v1 `
  --corpus-id $env:AI_KNOWLEDGE_CORPUS_ID `
  --manifest evaluation\graph\r3_pilot_20260903.json
```

The manifest reports both the requested ticker wave and any ticker excluded
because it has no fully reviewed eligible relation. It never claims coverage
for an excluded ticker. To select every currently eligible ticker without a
handwritten list, use `--all-eligible`.

After reviewing the dry-run manifest and running the gate audit with `--strict`,
activate the new release and atomically retire the previous active release:

```powershell
.\.venv\Scripts\python.exe backend\manage.py publish_graph_release `
  --release-id r3-corpus-wave1-YYYYMMDD-v1 `
  --corpus-id $env:AI_KNOWLEDGE_CORPUS_ID `
  --all-eligible --activate --replace-active
```

`--replace-active` is valid only with `--activate`. Both status changes occur in
the same database transaction; a failed build leaves the existing active release
unchanged. The command never approves pending identity, source, relation or
completeness reviews.
