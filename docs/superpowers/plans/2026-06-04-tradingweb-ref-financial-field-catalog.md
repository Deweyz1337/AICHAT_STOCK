# TRADINGWEB Reference Financial Field Catalog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `tradingweb_ref` semantic layer inside the existing `openclaw` VPS database so TRADINGWEB can serve verified financial field labels, translations, layout metadata, aliases, and batch provenance without mutating CLAW canonical financial fact tables.

**Architecture:** Keep `equity_core.stock_statements`, `equity_core.fiintrade_field_catalog`, and `equity_ratios.stock_ratios` as read-only canonical sources. Create app-owned schema `tradingweb_ref` for translations/layout/provenance, expose an enriched catalog view, and change `backend/clawdata` to load the semantic registry from DB with file fallback for local/offline safety. Runtime remains read-only; schema creation and sync run only with a dedicated migrator role during deploy.

**Tech Stack:** PostgreSQL on VPS, Django 5/DRF, psycopg via Django DB connection, Python management commands, JSON seed files, existing `clawdata` SimpleTestCase tests, direct VPS deploy scripts.

---

## Current Facts To Preserve

- VPS DB connection currently points to `openclaw`.
- Runtime user is currently `claw_readonly`; it cannot create temporary tables and should not own write privileges.
- `equity_core.fiintrade_field_catalog` has 559 rows and only one label column:
  `label`, with 34 known labels and 525 unlabeled rows.
- The catalog primary key is `(stmt_type, field_code)`.
- Existing backend registry is file-based:
  `backend/clawdata/verified_field_registry.json`.
- Existing backend API returns:
  `label`, `label_en`, `label_cn`, `label_tw`.
- `backend/clawdata/queries.py` currently contains statement allowlists and ratio field definitions.
- `tools/manual_translation_overrides.json` and `tools/compile_multilingual_registry.py` currently exist as untracked tooling.

## File Structure

- Create: `deploy/direct/sql/010_tradingweb_ref_financial_fields.sql`
  - Owns PostgreSQL DDL for `tradingweb_ref` schema, tables, indexes, view, and grants.
- Create: `backend/clawdata/financial_field_registry.py`
  - Owns loading the multilingual registry from DB, normalizing field codes, file fallback, and cache invalidation.
- Modify: `backend/clawdata/queries.py`
  - Stops reading JSON at import time; calls `financial_field_registry.get_financial_field_registry()`.
  - Keeps current statement/ratio response shapes unchanged.
- Create: `backend/clawdata/management/__init__.py`
- Create: `backend/clawdata/management/commands/__init__.py`
- Create: `backend/clawdata/management/commands/sync_financial_field_registry.py`
  - Idempotently imports translation seed JSON into `tradingweb_ref`.
- Create: `backend/clawdata/management/commands/audit_financial_field_registry.py`
  - Reads `fiintrade_field_catalog` and registry source, then writes a missing-coverage CSV for the remaining untranslated/unverified fields.
- Create: `tools/financial_fields/README.md`
  - Documents source files, generation flow, and review policy.
- Move/create: `tools/financial_fields/manual_translation_overrides.json`
  - Tracked translation override source.
- Create: `tools/financial_fields/financial_field_registry.seed.json`
  - Canonical seed format consumed by sync command.
- Modify: `scripts/deploy_direct.sh`
  - Adds optional schema/sync step gated by environment variables.
- Modify: `docs/CLAWDATA_API.md`
  - Documents DB-backed translation source and fallback behavior.
- Modify: `docs/DIRECT_VPS_DEPLOY.md`
  - Documents migrator role, SQL script, and sync command.
- Modify/Test: `backend/clawdata/tests.py`
  - Adds tests for DB registry loading, fallback, sync payload validation, and response labels.

---

### Task 1: Capture The DB-Backed Registry Contract In Tests

**Files:**
- Modify: `backend/clawdata/tests.py`
- Create later in Task 3: `backend/clawdata/financial_field_registry.py`

- [ ] **Step 1: Add failing tests for DB registry row normalization**

Append these tests near `FinancialReportResponseTests` in `backend/clawdata/tests.py`:

```python
from unittest.mock import patch

from clawdata.financial_field_registry import (
    build_registry_from_rows,
    normalize_field_code,
)


class FinancialFieldRegistryTests(SimpleTestCase):
    def test_normalize_field_code_lowercases_and_strips(self):
        self.assertEqual(normalize_field_code(" bsI141 "), "bsi141")
        self.assertEqual(normalize_field_code("otherAssetBank"), "otherassetbank")
        self.assertEqual(normalize_field_code(None), "")

    def test_build_registry_from_rows_uses_translation_columns(self):
        rows = [
            {
                "field_code": "bsI141",
                "label_vi": "Tài sản bảo hiểm",
                "label_en": "Insurance assets",
                "label_zh_cn": "保险资产",
                "label_zh_tw": "保險資產",
                "verification_status": "verified",
            }
        ]

        registry = build_registry_from_rows(rows)

        self.assertEqual(registry["bsi141"]["vi"], "Tài sản bảo hiểm")
        self.assertEqual(registry["bsi141"]["en"], "Insurance assets")
        self.assertEqual(registry["bsi141"]["zh_cn"], "保险资产")
        self.assertEqual(registry["bsi141"]["zh_tw"], "保險資產")
        self.assertEqual(registry["bsi141"]["verification_status"], "verified")

    def test_build_registry_skips_inactive_rows(self):
        rows = [
            {
                "field_code": "isa3",
                "label_vi": "Doanh thu thuần",
                "label_en": "Net revenue",
                "label_zh_cn": "净收入",
                "label_zh_tw": "淨收入",
                "verification_status": "verified",
                "is_active": False,
            }
        ]

        registry = build_registry_from_rows(rows)

        self.assertNotIn("isa3", registry)
```

- [ ] **Step 2: Run the focused tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata.tests.FinancialFieldRegistryTests --verbosity 2
```

Expected: fail with `ModuleNotFoundError` or import error because `clawdata.financial_field_registry` does not exist yet.

- [ ] **Step 3: Commit the failing tests**

```powershell
git add backend/clawdata/tests.py
git commit -m "test: define financial field registry loader contract"
```

---

### Task 2: Add The `tradingweb_ref` Database Schema Script

**Files:**
- Create: `deploy/direct/sql/010_tradingweb_ref_financial_fields.sql`

- [ ] **Step 1: Create the SQL file**

Create `deploy/direct/sql/010_tradingweb_ref_financial_fields.sql`:

```sql
BEGIN;

CREATE SCHEMA IF NOT EXISTS tradingweb_ref;

CREATE TABLE IF NOT EXISTS tradingweb_ref.translation_batches (
    id bigserial PRIMARY KEY,
    source_name text NOT NULL,
    source_hash text NOT NULL,
    field_count integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by text NOT NULL DEFAULT current_user,
    notes text NOT NULL DEFAULT '',
    UNIQUE (source_name, source_hash)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.financial_field_translations (
    stmt_type text NOT NULL,
    field_code text NOT NULL,
    normalized_field_code text GENERATED ALWAYS AS (lower(btrim(field_code))) STORED,
    label_vi text NOT NULL,
    label_en text,
    label_zh_cn text,
    label_zh_tw text,
    verification_status text NOT NULL DEFAULT 'verified',
    source_batch_id bigint REFERENCES tradingweb_ref.translation_batches(id),
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user,
    PRIMARY KEY (stmt_type, normalized_field_code),
    CHECK (stmt_type IN ('balance_sheet', 'income_statement', 'cash_flow', 'ratios')),
    CHECK (verification_status IN ('draft', 'verified', 'review_required', 'deprecated')),
    CHECK (btrim(label_vi) <> '')
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.financial_statement_layouts (
    stmt_type text NOT NULL,
    financial_schema text NOT NULL,
    field_code text NOT NULL,
    normalized_field_code text GENERATED ALWAYS AS (lower(btrim(field_code))) STORED,
    section text NOT NULL DEFAULT 'universal',
    display_order integer NOT NULL DEFAULT 9999,
    indent_level integer NOT NULL DEFAULT 0,
    is_total_row boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user,
    PRIMARY KEY (stmt_type, financial_schema, normalized_field_code),
    CHECK (stmt_type IN ('balance_sheet', 'income_statement', 'cash_flow', 'ratios')),
    CHECK (financial_schema IN ('corporate', 'banking', 'securities', 'insurance', 'all')),
    CHECK (indent_level >= 0)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.financial_field_aliases (
    alias_code text PRIMARY KEY,
    target_field_code text NOT NULL,
    normalized_alias_code text GENERATED ALWAYS AS (lower(btrim(alias_code))) STORED,
    normalized_target_field_code text GENERATED ALWAYS AS (lower(btrim(target_field_code))) STORED,
    source_batch_id bigint REFERENCES tradingweb_ref.translation_batches(id),
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user
);

CREATE INDEX IF NOT EXISTS idx_financial_field_translations_active
    ON tradingweb_ref.financial_field_translations (normalized_field_code)
    WHERE is_active;

CREATE INDEX IF NOT EXISTS idx_financial_statement_layouts_active
    ON tradingweb_ref.financial_statement_layouts (normalized_field_code, financial_schema)
    WHERE is_active;

CREATE OR REPLACE VIEW tradingweb_ref.financial_field_catalog_enriched AS
SELECT
    c.stmt_type,
    c.field_code,
    lower(btrim(c.field_code)) AS normalized_field_code,
    c.label AS catalog_label,
    c.label_status AS catalog_label_status,
    c.scope,
    c.prefix,
    c.inferred_stmt_type,
    c.is_key_field,
    c.row_count,
    c.symbol_count,
    c.period_count,
    c.year_min,
    c.year_max,
    c.latest_year,
    c.latest_period,
    c.latest_frequency,
    c.frequency_scope,
    c.sample_symbol,
    c.unit_note,
    c.source,
    c.updated_at AS catalog_updated_at,
    t.label_vi,
    t.label_en,
    t.label_zh_cn,
    t.label_zh_tw,
    t.verification_status,
    t.source_batch_id,
    t.updated_at AS translation_updated_at
FROM equity_core.fiintrade_field_catalog c
LEFT JOIN tradingweb_ref.financial_field_translations t
  ON t.stmt_type = c.stmt_type
 AND t.normalized_field_code = lower(btrim(c.field_code))
 AND t.is_active = true;

COMMIT;
```

- [ ] **Step 2: Validate SQL syntax locally with PostgreSQL if available**

If `psql` is installed:

```powershell
psql --version
```

Expected: prints a version. If unavailable, skip local syntax validation and rely on VPS dry-run in Task 9.

- [ ] **Step 3: Commit the schema script**

```powershell
git add deploy/direct/sql/010_tradingweb_ref_financial_fields.sql
git commit -m "db: add tradingweb reference financial field schema"
```

---

### Task 3: Implement The Registry Loader Module

**Files:**
- Create: `backend/clawdata/financial_field_registry.py`

- [ ] **Step 1: Create the loader module**

Create `backend/clawdata/financial_field_registry.py`:

```python
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from django.db import DatabaseError, connection


REGISTRY_FALLBACK_PATH = Path(__file__).with_name("verified_field_registry.json")


def normalize_field_code(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def build_registry_from_rows(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, str]]:
    registry: dict[str, dict[str, str]] = {}
    for row in rows:
        if row.get("is_active") is False:
            continue

        code = normalize_field_code(row.get("field_code"))
        if not code:
            continue

        entry = {
            "vi": row.get("label_vi"),
            "en": row.get("label_en"),
            "zh_cn": row.get("label_zh_cn"),
            "zh_tw": row.get("label_zh_tw"),
            "verification_status": row.get("verification_status"),
        }
        registry[code] = {
            key: value
            for key, value in entry.items()
            if value is not None and str(value).strip() != ""
        }

    return registry


def _load_registry_from_file() -> dict[str, dict[str, str]]:
    raw = json.loads(REGISTRY_FALLBACK_PATH.read_text(encoding="utf-8"))
    return {normalize_field_code(code): labels for code, labels in raw.items()}


def _load_translation_rows_from_db() -> list[dict[str, Any]]:
    sql = """
        SELECT
            stmt_type,
            field_code,
            label_vi,
            label_en,
            label_zh_cn,
            label_zh_tw,
            verification_status,
            is_active
        FROM tradingweb_ref.financial_field_translations
        WHERE is_active = true
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql)
        columns = [col[0] for col in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


@lru_cache(maxsize=1)
def get_financial_field_registry() -> dict[str, dict[str, str]]:
    try:
        rows = _load_translation_rows_from_db()
    except DatabaseError:
        return _load_registry_from_file()

    registry = build_registry_from_rows(rows)
    if registry:
        return registry
    return _load_registry_from_file()


def clear_financial_field_registry_cache() -> None:
    get_financial_field_registry.cache_clear()
```

- [ ] **Step 2: Run registry loader tests**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata.tests.FinancialFieldRegistryTests --verbosity 2
```

Expected: all `FinancialFieldRegistryTests` pass.

- [ ] **Step 3: Commit**

```powershell
git add backend/clawdata/financial_field_registry.py backend/clawdata/tests.py
git commit -m "feat: add financial field registry loader"
```

---

### Task 4: Wire The Loader Into `clawdata.queries`

**Files:**
- Modify: `backend/clawdata/queries.py`
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Replace import-time JSON loading**

In `backend/clawdata/queries.py`, remove:

```python
import json
from pathlib import Path

VERIFIED_FIELD_REGISTRY = json.loads(
    (Path(__file__).with_name('verified_field_registry.json')).read_text(encoding='utf-8')
)
```

Add:

```python
from clawdata.financial_field_registry import get_financial_field_registry
```

- [ ] **Step 2: Update label lookup helpers**

Find `_registry_labels_for_field` and replace the registry lookup with:

```python
def _registry_labels_for_field(field_code: str | None) -> dict[str, str]:
    registry = get_financial_field_registry()
    return registry.get(str(field_code or '').lower()) or {}
```

If the code currently reads `VERIFIED_FIELD_REGISTRY` directly in more than one place, replace each read with `get_financial_field_registry()`.

- [ ] **Step 3: Run existing financial report tests**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata.tests.FinancialReportResponseTests --verbosity 2
```

Expected: pass. These tests should pass through file fallback because local `tradingweb_ref` tables probably do not exist yet.

- [ ] **Step 4: Run full clawdata tests**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata --verbosity 2
```

Expected: 76 tests pass.

- [ ] **Step 5: Commit**

```powershell
git add backend/clawdata/queries.py backend/clawdata/tests.py
git commit -m "refactor: load financial field labels through registry service"
```

---

### Task 5: Track Translation Seed Tooling

**Files:**
- Create: `tools/financial_fields/README.md`
- Move: `tools/manual_translation_overrides.json` to `tools/financial_fields/manual_translation_overrides.json`
- Move: `tools/compile_multilingual_registry.py` to `tools/financial_fields/compile_multilingual_registry.py`
- Create: `tools/financial_fields/financial_field_registry.seed.json`

- [ ] **Step 1: Create the tooling directory**

Run:

```powershell
New-Item -ItemType Directory -Force tools\financial_fields
```

- [ ] **Step 2: Move existing source files**

Run:

```powershell
git add tools\manual_translation_overrides.json tools\compile_multilingual_registry.py
git mv tools\manual_translation_overrides.json tools\financial_fields\manual_translation_overrides.json
git mv tools\compile_multilingual_registry.py tools\financial_fields\compile_multilingual_registry.py
```

If `git mv` fails because files are still untracked, use:

```powershell
Move-Item tools\manual_translation_overrides.json tools\financial_fields\manual_translation_overrides.json
Move-Item tools\compile_multilingual_registry.py tools\financial_fields\compile_multilingual_registry.py
git add tools\financial_fields\manual_translation_overrides.json tools\financial_fields\compile_multilingual_registry.py
```

- [ ] **Step 3: Create a seed JSON from the current runtime registry**

Run:

```powershell
Copy-Item backend\clawdata\verified_field_registry.json tools\financial_fields\financial_field_registry.seed.json
git add tools\financial_fields\financial_field_registry.seed.json
```

- [ ] **Step 4: Create README**

Create `tools/financial_fields/README.md`:

```markdown
# Financial Field Translation Tooling

This directory contains TRADINGWEB-owned semantic metadata for financial
statement fields.

Runtime values still come from:

- `equity_core.stock_statements`
- `equity_core.fiintrade_field_catalog`
- `equity_ratios.stock_ratios`

The files here only define labels, translations, aliases, and import seeds.

## Files

- `financial_field_registry.seed.json`: current approved runtime labels keyed by lower-case field code.
- `manual_translation_overrides.json`: reviewed overrides for multilingual labels.
- `compile_multilingual_registry.py`: helper for rebuilding flat JSON from bridge-style data.

## Policy

Every public label must have Vietnamese, English, Simplified Chinese, and
Traditional Chinese before `verification_status=verified`.

Untranslated fields should be exported with:

```powershell
.\.venv\Scripts\python.exe backend\manage.py audit_financial_field_registry --output tools\financial_fields\missing_financial_field_translations.csv
```

Do not edit `equity_core.fiintrade_field_catalog` directly for TRADINGWEB labels.
Use `tradingweb_ref.financial_field_translations`.
```

- [ ] **Step 5: Commit**

```powershell
git add tools\financial_fields
git commit -m "chore: track financial field translation tooling"
```

---

### Task 6: Add The Sync Management Command

**Files:**
- Create: `backend/clawdata/management/__init__.py`
- Create: `backend/clawdata/management/commands/__init__.py`
- Create: `backend/clawdata/management/commands/sync_financial_field_registry.py`
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Add validation tests for seed conversion**

Append to `FinancialFieldRegistryTests`:

```python
from clawdata.management.commands.sync_financial_field_registry import build_translation_records


class FinancialFieldRegistrySyncTests(SimpleTestCase):
    def test_build_translation_records_requires_vietnamese_label(self):
        seed = {
            "isa3": {
                "en": "Net revenue",
                "zh_cn": "净收入",
                "zh_tw": "淨收入",
            }
        }

        with self.assertRaisesMessage(ValueError, "missing vi label for isa3"):
            build_translation_records(seed)

    def test_build_translation_records_maps_ratio_to_stmt_type_ratios(self):
        seed = {
            "roe": {
                "vi": "ROE",
                "en": "ROE",
                "zh_cn": "净资产收益率",
                "zh_tw": "股東權益報酬率",
            }
        }

        records = build_translation_records(seed)

        self.assertEqual(records[0]["stmt_type"], "ratios")
        self.assertEqual(records[0]["field_code"], "roe")
        self.assertEqual(records[0]["label_vi"], "ROE")
```

- [ ] **Step 2: Create package directories**

Run:

```powershell
New-Item -ItemType Directory -Force backend\clawdata\management\commands
New-Item -ItemType File -Force backend\clawdata\management\__init__.py
New-Item -ItemType File -Force backend\clawdata\management\commands\__init__.py
```

- [ ] **Step 3: Create sync command**

Create `backend/clawdata/management/commands/sync_financial_field_registry.py`:

```python
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from clawdata.financial_field_registry import clear_financial_field_registry_cache, normalize_field_code
from clawdata.queries import RATIO_FIELD_DEFINITIONS, STATEMENT_REPORT_TYPES


DEFAULT_SEED_PATH = Path(__file__).resolve().parents[4] / "tools" / "financial_fields" / "financial_field_registry.seed.json"

RATIO_CODES = {field for field, _, _ in RATIO_FIELD_DEFINITIONS}
STATEMENT_PREFIX_TO_TYPE = {
    "bsa": "balance_sheet",
    "bsb": "balance_sheet",
    "bsi": "balance_sheet",
    "bss": "balance_sheet",
    "cfa": "cash_flow",
    "cfb": "cash_flow",
    "cfi": "cash_flow",
    "cfs": "cash_flow",
    "ope": "cash_flow",
    "isa": "income_statement",
    "isb": "income_statement",
    "isi": "income_statement",
    "iss": "income_statement",
    "ebi": "income_statement",
    "rtq": "income_statement",
}


def infer_stmt_type(field_code: str) -> str:
    code = normalize_field_code(field_code)
    if code in RATIO_CODES:
        return "ratios"
    for prefix, stmt_type in STATEMENT_PREFIX_TO_TYPE.items():
        if code.startswith(prefix):
            return stmt_type
    raise ValueError(f"cannot infer stmt_type for {field_code}")


def build_translation_records(seed: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for field_code, labels in sorted(seed.items()):
        code = normalize_field_code(field_code)
        if not code:
            continue
        vi = labels.get("vi")
        if not vi:
            raise ValueError(f"missing vi label for {code}")
        records.append({
            "stmt_type": infer_stmt_type(code),
            "field_code": code,
            "label_vi": vi,
            "label_en": labels.get("en"),
            "label_zh_cn": labels.get("zh_cn"),
            "label_zh_tw": labels.get("zh_tw"),
            "verification_status": labels.get("verification_status", "verified"),
        })
    return records


class Command(BaseCommand):
    help = "Sync TRADINGWEB financial field translation seed into tradingweb_ref tables."

    def add_arguments(self, parser):
        parser.add_argument("--seed", default=str(DEFAULT_SEED_PATH))
        parser.add_argument("--source-name", default="financial_field_registry.seed.json")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        seed_path = Path(options["seed"])
        if not seed_path.exists():
            raise CommandError(f"seed file not found: {seed_path}")

        seed_text = seed_path.read_text(encoding="utf-8")
        source_hash = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
        seed = json.loads(seed_text)

        try:
            records = build_translation_records(seed)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if options["dry_run"]:
            self.stdout.write(f"Validated {len(records)} records from {seed_path}")
            return

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO tradingweb_ref.translation_batches
                        (source_name, source_hash, field_count, notes)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (source_name, source_hash)
                    DO UPDATE SET field_count = EXCLUDED.field_count
                    RETURNING id
                    """,
                    [options["source_name"], source_hash, len(records), f"Imported from {seed_path}"],
                )
                batch_id = cursor.fetchone()[0]

                for record in records:
                    cursor.execute(
                        """
                        INSERT INTO tradingweb_ref.financial_field_translations
                            (stmt_type, field_code, label_vi, label_en, label_zh_cn, label_zh_tw,
                             verification_status, source_batch_id, is_active, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true, now())
                        ON CONFLICT (stmt_type, normalized_field_code)
                        DO UPDATE SET
                            field_code = EXCLUDED.field_code,
                            label_vi = EXCLUDED.label_vi,
                            label_en = EXCLUDED.label_en,
                            label_zh_cn = EXCLUDED.label_zh_cn,
                            label_zh_tw = EXCLUDED.label_zh_tw,
                            verification_status = EXCLUDED.verification_status,
                            source_batch_id = EXCLUDED.source_batch_id,
                            is_active = true,
                            updated_at = now()
                        """,
                        [
                            record["stmt_type"],
                            record["field_code"],
                            record["label_vi"],
                            record["label_en"],
                            record["label_zh_cn"],
                            record["label_zh_tw"],
                            record["verification_status"],
                            batch_id,
                        ],
                    )

        clear_financial_field_registry_cache()
        self.stdout.write(self.style.SUCCESS(f"Synced {len(records)} financial field translations"))
```

- [ ] **Step 4: Run sync tests**

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata.tests.FinancialFieldRegistrySyncTests --verbosity 2
```

Expected: pass.

- [ ] **Step 5: Run dry-run command**

```powershell
.\.venv\Scripts\python.exe backend\manage.py sync_financial_field_registry --dry-run
```

Expected: validates the seed and prints a record count. If this fails with `missing vi label`, fix the seed by using existing `backend/clawdata/verified_field_registry.json` values that already contain `vi`; do not invent labels in code.

- [ ] **Step 6: Commit**

```powershell
git add backend/clawdata/management backend/clawdata/tests.py
git commit -m "feat: add financial field registry sync command"
```

---

### Task 7: Add Missing Coverage Audit Command

**Files:**
- Create: `backend/clawdata/management/commands/audit_financial_field_registry.py`
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Add helper tests**

Append:

```python
from clawdata.management.commands.audit_financial_field_registry import find_missing_catalog_codes


class FinancialFieldRegistryAuditTests(SimpleTestCase):
    def test_find_missing_catalog_codes_normalizes_case(self):
        catalog = [
            {"stmt_type": "balance_sheet", "field_code": "bsI141", "row_count": 10},
            {"stmt_type": "income_statement", "field_code": "isa3", "row_count": 20},
        ]
        registry = {"bsi141": {"vi": "Tài sản bảo hiểm"}}

        missing = find_missing_catalog_codes(catalog, registry)

        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["field_code"], "isa3")
```

- [ ] **Step 2: Create audit command**

Create `backend/clawdata/management/commands/audit_financial_field_registry.py`:

```python
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand
from django.db import connection

from clawdata.financial_field_registry import get_financial_field_registry, normalize_field_code


def find_missing_catalog_codes(
    catalog_rows: list[dict[str, Any]],
    registry: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    registry_codes = {normalize_field_code(code) for code in registry}
    missing = []
    for row in catalog_rows:
        code = normalize_field_code(row["field_code"])
        if code not in registry_codes:
            missing.append(row)
    return sorted(missing, key=lambda item: int(item.get("row_count") or 0), reverse=True)


class Command(BaseCommand):
    help = "Export fiintrade catalog fields that are missing TRADINGWEB translations."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="tools/financial_fields/missing_financial_field_translations.csv",
        )

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("SET statement_timeout TO '30s'")
            cursor.execute(
                """
                SELECT
                    stmt_type, field_code, prefix, scope, row_count, symbol_count,
                    period_count, year_min, year_max, latest_year, latest_period,
                    latest_frequency, label, unit_note
                FROM equity_core.fiintrade_field_catalog
                ORDER BY stmt_type, field_code
                """
            )
            columns = [col[0] for col in cursor.description]
            catalog_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

        missing = find_missing_catalog_codes(catalog_rows, get_financial_field_registry())
        output_path = Path(options["output"])
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with output_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=[
                "stmt_type", "field_code", "prefix", "scope", "row_count",
                "symbol_count", "period_count", "year_min", "year_max",
                "latest_year", "latest_period", "latest_frequency", "label", "unit_note",
            ])
            writer.writeheader()
            writer.writerows(missing)

        self.stdout.write(self.style.SUCCESS(f"Exported {len(missing)} missing fields to {output_path}"))
```

- [ ] **Step 3: Run audit tests**

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata.tests.FinancialFieldRegistryAuditTests --verbosity 2
```

Expected: pass.

- [ ] **Step 4: Run the audit command**

```powershell
.\.venv\Scripts\python.exe backend\manage.py audit_financial_field_registry --output tools\financial_fields\missing_financial_field_translations.csv
```

Expected: writes a CSV. Based on current VPS data, expect roughly 266 missing catalog fields before manual enrichment is complete.

- [ ] **Step 5: Commit command and generated audit CSV**

```powershell
git add backend/clawdata/management/commands/audit_financial_field_registry.py backend/clawdata/tests.py tools/financial_fields/missing_financial_field_translations.csv
git commit -m "feat: audit missing financial field translations"
```

---

### Task 8: Add Layout Seed And Sync Support

**Files:**
- Create: `tools/financial_fields/financial_statement_layouts.seed.json`
- Modify: `backend/clawdata/management/commands/sync_financial_field_registry.py`

- [ ] **Step 1: Create minimal layout seed for current verified fields**

Create `tools/financial_fields/financial_statement_layouts.seed.json`:

```json
[
  {
    "stmt_type": "income_statement",
    "financial_schema": "all",
    "field_code": "isa3",
    "section": "universal",
    "display_order": 3,
    "indent_level": 0,
    "is_total_row": false
  },
  {
    "stmt_type": "income_statement",
    "financial_schema": "all",
    "field_code": "isa22",
    "section": "universal",
    "display_order": 22,
    "indent_level": 0,
    "is_total_row": true
  },
  {
    "stmt_type": "balance_sheet",
    "financial_schema": "all",
    "field_code": "bsa53",
    "section": "universal",
    "display_order": 53,
    "indent_level": 0,
    "is_total_row": true
  },
  {
    "stmt_type": "cash_flow",
    "financial_schema": "all",
    "field_code": "cfa35",
    "section": "universal",
    "display_order": 35,
    "indent_level": 0,
    "is_total_row": true
  }
]
```

This seed is intentionally minimal. It proves the import path. Full layout enrichment should be a separate curated batch generated from the verified mapping source and reviewed before activation.

- [ ] **Step 2: Extend sync command arguments**

In `sync_financial_field_registry.py`, add:

```python
DEFAULT_LAYOUT_PATH = Path(__file__).resolve().parents[4] / "tools" / "financial_fields" / "financial_statement_layouts.seed.json"
```

In `add_arguments`, add:

```python
parser.add_argument("--layouts", default=str(DEFAULT_LAYOUT_PATH))
```

- [ ] **Step 3: Add layout import helper**

Add:

```python
def build_layout_records(layout_seed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    records = []
    for item in layout_seed:
        field_code = normalize_field_code(item.get("field_code"))
        if not field_code:
            raise ValueError("layout field_code is required")
        records.append({
            "stmt_type": item["stmt_type"],
            "financial_schema": item.get("financial_schema", "all"),
            "field_code": field_code,
            "section": item.get("section", "universal"),
            "display_order": int(item.get("display_order", 9999)),
            "indent_level": int(item.get("indent_level", 0)),
            "is_total_row": bool(item.get("is_total_row", False)),
        })
    return records
```

- [ ] **Step 4: Insert layouts after translation records**

Inside the existing transaction, after translations are inserted:

```python
layout_path = Path(options["layouts"])
if layout_path.exists():
    layout_records = build_layout_records(json.loads(layout_path.read_text(encoding="utf-8")))
    for record in layout_records:
        cursor.execute(
            """
            INSERT INTO tradingweb_ref.financial_statement_layouts
                (stmt_type, financial_schema, field_code, section, display_order,
                 indent_level, is_total_row, is_active, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, true, now())
            ON CONFLICT (stmt_type, financial_schema, normalized_field_code)
            DO UPDATE SET
                field_code = EXCLUDED.field_code,
                section = EXCLUDED.section,
                display_order = EXCLUDED.display_order,
                indent_level = EXCLUDED.indent_level,
                is_total_row = EXCLUDED.is_total_row,
                is_active = true,
                updated_at = now()
            """,
            [
                record["stmt_type"],
                record["financial_schema"],
                record["field_code"],
                record["section"],
                record["display_order"],
                record["indent_level"],
                record["is_total_row"],
            ],
        )
```

- [ ] **Step 5: Add and run helper tests**

Append:

```python
from clawdata.management.commands.sync_financial_field_registry import build_layout_records


class FinancialFieldLayoutSyncTests(SimpleTestCase):
    def test_build_layout_records_normalizes_field_code(self):
        records = build_layout_records([
            {
                "stmt_type": "balance_sheet",
                "financial_schema": "all",
                "field_code": " BSA53 ",
                "display_order": 53,
            }
        ])

        self.assertEqual(records[0]["field_code"], "bsa53")
        self.assertEqual(records[0]["section"], "universal")
        self.assertEqual(records[0]["indent_level"], 0)
```

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test clawdata.tests.FinancialFieldLayoutSyncTests --verbosity 2
```

Expected: pass.

- [ ] **Step 6: Commit**

```powershell
git add tools/financial_fields/financial_statement_layouts.seed.json backend/clawdata/management/commands/sync_financial_field_registry.py backend/clawdata/tests.py
git commit -m "feat: sync financial statement layout seed"
```

---

### Task 9: Add Direct VPS Deploy Integration

**Files:**
- Modify: `scripts/deploy_direct.sh`
- Modify: `.env.vps.example`
- Modify: `.env.prod.example`

- [ ] **Step 1: Add environment flags**

Append to `.env.vps.example` and `.env.prod.example`:

```text
# TRADINGWEB reference schema sync
TRADINGWEB_REF_SCHEMA_ENABLED=False
TRADINGWEB_REF_SQL_PATH=deploy/direct/sql/010_tradingweb_ref_financial_fields.sql
TRADINGWEB_REF_SYNC_ENABLED=False
```

- [ ] **Step 2: Add deploy script step after Django migrations**

In `scripts/deploy_direct.sh`, after:

```bash
echo "  → Migrations applied"
```

add:

```bash
# --------------- Optional: TRADINGWEB reference schema ---------------
if [[ "$(read_env_var TRADINGWEB_REF_SCHEMA_ENABLED || printf 'False')" == "True" ]]; then
    REF_SQL_PATH="$(read_env_var TRADINGWEB_REF_SQL_PATH || printf 'deploy/direct/sql/010_tradingweb_ref_financial_fields.sql')"
    echo ""
    echo "[4b/9] Apply TRADINGWEB reference schema"
    set -a
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    set +a
    "$APP_DIR/.venv/bin/python" - <<PY
from pathlib import Path
from django.db import connection
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
sql_path = Path("$APP_DIR") / "$REF_SQL_PATH"
with connection.cursor() as cursor:
    cursor.execute(sql_path.read_text(encoding="utf-8"))
print(f"Applied {sql_path}")
PY
fi

if [[ "$(read_env_var TRADINGWEB_REF_SYNC_ENABLED || printf 'False')" == "True" ]]; then
    echo ""
    echo "[4c/9] Sync financial field translations"
    "$APP_DIR/.venv/bin/python" manage.py sync_financial_field_registry
fi
```

This keeps the production default off. The operator enables it only when running with a DB role that has rights to create/write `tradingweb_ref`.

- [ ] **Step 3: Run shell syntax check if Bash is available**

```powershell
bash -n scripts/deploy_direct.sh
```

Expected: no output and exit code 0.

- [ ] **Step 4: Commit**

```powershell
git add scripts/deploy_direct.sh .env.vps.example .env.prod.example
git commit -m "deploy: add optional tradingweb reference sync"
```

---

### Task 10: Document Role, Grants, And Operator Flow

**Files:**
- Modify: `docs/DIRECT_VPS_DEPLOY.md`
- Modify: `docs/CLAWDATA_API.md`

- [ ] **Step 1: Add VPS role setup to deploy docs**

In `docs/DIRECT_VPS_DEPLOY.md`, add a section after PostgreSQL connection verification:

```markdown
### TRADINGWEB reference schema

Financial field labels and translations are stored in app-owned schema
`tradingweb_ref`. Do not write these labels into `equity_core`.

Recommended roles:

```sql
CREATE ROLE tradingweb_ref_migrator WITH LOGIN PASSWORD '<strong-password>';
GRANT CONNECT ON DATABASE openclaw TO tradingweb_ref_migrator;
GRANT USAGE ON SCHEMA equity_core, equity_ratios TO tradingweb_ref_migrator;
GRANT SELECT ON ALL TABLES IN SCHEMA equity_core, equity_ratios TO tradingweb_ref_migrator;
GRANT CREATE ON DATABASE openclaw TO tradingweb_ref_migrator;
```

Run schema setup with the migrator role:

```bash
POSTGRES_USER=tradingweb_ref_migrator \
POSTGRES_PASSWORD='<strong-password>' \
/opt/tradingweb/.venv/bin/python /opt/tradingweb/backend/manage.py shell < /opt/tradingweb/deploy/direct/sql/010_tradingweb_ref_financial_fields.sql
```

Then sync translations:

```bash
cd /opt/tradingweb/backend
/opt/tradingweb/.venv/bin/python manage.py sync_financial_field_registry
```

Runtime role only needs:

```sql
GRANT USAGE ON SCHEMA tradingweb_ref TO claw_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA tradingweb_ref TO claw_readonly;
```
```

- [ ] **Step 2: Add API source note**

In `docs/CLAWDATA_API.md`, add:

```markdown
Financial field labels are resolved in this order:

1. `tradingweb_ref.financial_field_translations` when the schema exists and has active rows.
2. `backend/clawdata/verified_field_registry.json` as local/offline fallback.
3. Raw catalog label or `field_code` only when no verified label exists.

The API response shape stays stable:

```json
{
  "field_code": "isa3",
  "label": "Doanh thu thuần về hoạt động kinh doanh",
  "label_en": "Net revenue",
  "label_cn": "净收入",
  "label_tw": "淨收入"
}
```
```

- [ ] **Step 3: Commit**

```powershell
git add docs/DIRECT_VPS_DEPLOY.md docs/CLAWDATA_API.md
git commit -m "docs: document financial field reference schema"
```

---

### Task 11: VPS Dry Run And Smoke Verification

**Files:**
- No source edits unless verification exposes a bug.

- [ ] **Step 1: Confirm current runtime still works with fallback**

Run locally before any DB schema is applied:

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py test clawdata --verbosity 2
```

Expected: `System check identified no issues` and all clawdata tests pass.

- [ ] **Step 2: Ask operator to run schema SQL with migrator credentials**

Do not run schema creation with `claw_readonly`. Use a role with `CREATE` on `openclaw`.

Command shape on VPS:

```bash
cd /opt/tradingweb
set -a
. /etc/tradingweb/backend.env
set +a
POSTGRES_USER=tradingweb_ref_migrator POSTGRES_PASSWORD='<strong-password>' \
  /opt/tradingweb/.venv/bin/python backend/manage.py dbshell < deploy/direct/sql/010_tradingweb_ref_financial_fields.sql
```

Expected: SQL completes without permission errors.

- [ ] **Step 3: Run sync with migrator credentials**

```bash
cd /opt/tradingweb/backend
POSTGRES_USER=tradingweb_ref_migrator POSTGRES_PASSWORD='<strong-password>' \
  /opt/tradingweb/.venv/bin/python manage.py sync_financial_field_registry
```

Expected: prints `Synced N financial field translations`.

- [ ] **Step 4: Grant runtime SELECT permissions**

Run on VPS:

```sql
GRANT USAGE ON SCHEMA tradingweb_ref TO claw_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA tradingweb_ref TO claw_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA tradingweb_ref
    GRANT SELECT ON TABLES TO claw_readonly;
```

- [ ] **Step 5: Verify runtime can read the DB-backed registry**

Run locally or on VPS with runtime credentials:

```powershell
.\.venv\Scripts\python.exe backend\manage.py shell -c "from clawdata.financial_field_registry import get_financial_field_registry; r=get_financial_field_registry(); print(len(r), r.get('isa3'))"
```

Expected: prints a non-zero registry count and `isa3` labels.

- [ ] **Step 6: Run API smoke**

Run:

```powershell
$urls = @(
  'http://127.0.0.1:8000/api/v1/core/health/',
  'http://127.0.0.1:8000/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=1&term_type=2'
)
foreach ($url in $urls) {
  $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 30
  "$($r.StatusCode) $url bytes=$($r.Content.Length)"
}
```

Expected: both return HTTP 200.

- [ ] **Step 7: Commit any bug fixes from dry run**

If no code changes were needed, skip this step. If fixes were needed:

```powershell
git add <changed-files>
git commit -m "fix: stabilize financial field registry sync"
```

---

### Task 12: Final Verification And Handoff

**Files:**
- Modify: `docs/MIGRATION_AUDIT.md` or create `docs/FINANCIAL_FIELD_REFERENCE_AUDIT.md`

- [ ] **Step 1: Run final local verification**

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py test clawdata --verbosity 2
cd frontend
npm run build
```

Expected:

- Django check passes.
- All clawdata tests pass.
- Frontend build passes. Existing Vite chunk-size warning is acceptable unless a new build error appears.

- [ ] **Step 2: Run active reference scan**

```powershell
rg -n -i "vnengine|vnengine\\.xyz" backend frontend README.md ARCHITECTURE.md docs deploy infra scripts .env.prod.example .env.vps.example -g '!docs/MIGRATION_AUDIT.md' -g '!docs/superpowers/plans/**' -g '!legacy/**'
```

Expected: no active hits.

- [ ] **Step 3: Record final audit**

Create `docs/FINANCIAL_FIELD_REFERENCE_AUDIT.md`:

```markdown
# Financial Field Reference Audit

Date: 2026-06-04

## DB Baseline

- `equity_core.fiintrade_field_catalog`: 559 rows.
- Initial known catalog labels: 34.
- Runtime registry source: `tradingweb_ref.financial_field_translations` with file fallback.

## Verification

- `manage.py check`: passed.
- `manage.py test clawdata --verbosity 2`: passed.
- `npm run build`: passed.
- Financial reports endpoint smoke: passed.

## Remaining Manual Work

- Review `tools/financial_fields/missing_financial_field_translations.csv`.
- Add translations for missing high-row-count fields in reviewed batches.
- Re-run `sync_financial_field_registry` after each reviewed batch.
```

- [ ] **Step 4: Commit audit**

```powershell
git add docs/FINANCIAL_FIELD_REFERENCE_AUDIT.md
git commit -m "docs: audit financial field reference layer"
```

---

## Self-Review

**Spec coverage:** This plan implements the accepted Phase 1 option: same `openclaw` DB, separate `tradingweb_ref` schema, no mutation of `equity_core.fiintrade_field_catalog`, DB-backed labels, fallback file, deploy flow, and missing-field audit.

**Placeholder scan:** Manual translation completion is explicitly modeled as an exported CSV and reviewed batch process, not hidden as an unspecified code step.

**Type consistency:** Runtime label keys remain `vi`, `en`, `zh_cn`, `zh_tw` internally and `label`, `label_en`, `label_cn`, `label_tw` in API responses. DB columns use `label_vi`, `label_en`, `label_zh_cn`, `label_zh_tw`.

**Risk notes:**

- The current `claw_readonly` role cannot create temp tables or schema objects. Schema setup and sync require a migrator role.
- The initial seed only covers currently verified registry fields. Full 559-field coverage requires reviewed translation batches.
- The deploy script step is intentionally gated off by default.
