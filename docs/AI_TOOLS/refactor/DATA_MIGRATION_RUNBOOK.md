# R1 Data Migration Runbook

> Status: `EXPAND APPLIED — RUNTIME CUTOVER PENDING`
> Scope: additive R1 Chat v2 tables in the existing `openclaw` database.

## Migration policy

The R1 migration uses the existing PostgreSQL database and the existing
`tradingweb_app` schema. It does not alter, rename, backfill, or delete legacy
Chat or Trading Agents tables.

```text
tradingweb_app.ai_chat_*             legacy historical/runtime tables
tradingweb_app.ai_analysis_*         Trading Agents / AnalysisRun tables
tradingweb_app.ai_chat_*_v2          R1 Chat runtime tables
```

The v2 tables are additive because the old tables do not contain reliable turn,
evidence, publication, idempotency, or append-only usage semantics. Historical
rows may be migrated later through a reviewed one-time backfill, but the new
runtime must not invent claims or provenance from unstructured legacy rows.

## Applied production migration

Date: `2026-07-18`
Connection: existing local SSH tunnel `127.0.0.1:15432` to VPS PostgreSQL 14.23
Database: `openclaw`
Schema: `tradingweb_app`
Migration: `ai_chat.0001_initial`

Preflight plan contained only these additive operations:

```text
Create model ChatConversation  -> ai_chat_conversations_v2
Create model ChatTurn          -> ai_chat_turns_v2
Create model ChatEvent         -> ai_chat_events_v2
Create model ChatEvidence      -> ai_chat_evidence_v2
Create model ChatUsageLedger   -> ai_chat_usage_ledger_v2
```

Post-migration verification:

```text
ai_chat_conversations_v2  0 rows
ai_chat_turns_v2          0 rows
ai_chat_events_v2         0 rows
ai_chat_evidence_v2       0 rows
ai_chat_usage_ledger_v2   0 rows
```

Legacy row counts were unchanged:

```text
ai_chat_sessions       40
ai_chat_messages       86
ai_chat_tool_calls     140
ai_chat_usage          69
```

`AI_CHAT_V2_ENABLED` remains disabled. Applying this migration did not expose an
endpoint or change legacy serving behavior.

## Repeatable preflight

Run from a reviewed release checkout with the production environment loaded:

```powershell
python manage.py migrate ai_chat --plan
python manage.py check
```

The plan must contain only `ai_chat.0001_initial` (or an explicitly reviewed
later additive migration). Stop if the plan contains `AlterField`, `RemoveField`,
`DeleteModel`, `RunPython` backfill, or any legacy table operation.

Apply only after the release artifact and database backup decision are recorded:

```powershell
python manage.py migrate ai_chat --noinput
```

Verify using PostgreSQL metadata and row counts. The verification must confirm:

1. all five `_v2` tables exist in `tradingweb_app`;
2. `tradingweb_app.django_migrations` contains `ai_chat.0001_initial`;
3. old `ai_chat_*` and `ai_analysis_*` tables still exist;
4. no legacy row count changed;
5. v2 endpoint remains disabled until the R1 cutover gate passes.

## Backfill policy

No historical backfill is part of the first additive migration. If product later
requires old history in the v2 UI, create a separate reviewed command/migration
that:

- maps sessions to conversations only where ownership is unambiguous;
- marks imported turns as historical/read-only;
- preserves original IDs and timestamps;
- never converts a legacy tool result into accepted evidence automatically;
- never counts imported usage as new R1 cost or contribution-margin data;
- is idempotent and produces a reconciliation report.

## Rollback

The first rollback action is to disable the v2 process/endpoint and activate the
previous release artifact. Do not drop the five v2 tables in the first cutover
rollback. Dropping them requires a later retention decision, backup verification,
and an explicit destructive migration approval.
