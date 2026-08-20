# Canonical Financial Fields Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild financial report data flow so it uses CLAW canonical fields directly and does not depend on VNEngine `norm_*` concepts.

**Architecture:** Backend exposes canonical field rows keyed by `field_code`, with labels, units, source table, section, and verification metadata derived from CLAW DB and verified mapping docs. Frontend renders the same financial report UI using this canonical contract instead of `report_norm_id` and `norm_*` fields.

**Tech Stack:** Django REST Framework, PostgreSQL read-only canonical CLAW DB, React, TypeScript, Vite.

---

### Task 1: Backend Canonical Contract

**Files:**
- Modify: `backend/clawdata/tests.py`
- Modify: `backend/clawdata/queries.py`

- [ ] Write failing tests that `build_financial_report_response()` returns `field_code`, `label`, `unit`, `source_table`, `section`, `display_order`, `verified_status`, and no key starting with `norm_` or named `report_norm_id`.
- [ ] Write failing tests that `build_ratio_report_response()` returns `stock_ratios` fields with canonical `field_code` equal to the clean column name and percent values converted from decimal to display percent.
- [ ] Implement minimal canonical value builders and remove `norm_*` output from `clawdata` financial responses.
- [ ] Run `python manage.py test clawdata --verbosity 2`.

### Task 2: Frontend Canonical Types and Renderer

**Files:**
- Modify: `frontend/src/lib/hooks/useFinancialReports.ts`
- Modify: `frontend/src/components/company/FinancialReportTable.tsx`
- Modify: `frontend/src/pages/CompanyDetail.tsx`

- [ ] Rename frontend financial row type to canonical field names.
- [ ] Replace all financial table row access from `report_norm_id`/`norm_*` to `field_code`/`label`/`unit`/`style`/`level`/`section`.
- [ ] Keep existing UI behavior: period grouping, value scaling for monetary rows, percentage formatting, BCTT sections.
- [ ] Run `npm run lint` and `npm run build`.

### Task 3: Field Audit Document

**Files:**
- Create: `docs/CLAW_FINANCIAL_FIELD_AUDIT.md`

- [ ] Query `equity_core.stock_statements`, `equity_core.fiintrade_field_catalog`, and `equity_ratios.stock_ratios`.
- [ ] Report counts by report type, frequency, symbols, fields, year range, and catalog coverage.
- [ ] Report ratio column units and verified mapping coverage from `FIELD_MAPPING_VERIFIED.md`.
- [ ] Document unit rules and known caveats.

### Task 4: Integration Verification

**Files:**
- No new files.

- [ ] Smoke test `/api/v1/financials/reports/?ticker=AAA&type=BCTT&limit=2&term_type=2`.
- [ ] Smoke test `KQKD`, `CDKT`, `LCTT`, and `CSTC` separately.
- [ ] Verify response body contains no `norm_*` keys.
- [ ] Run `python manage.py check`.
- [ ] Run frontend lint and production build.
