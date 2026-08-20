# Big Snapshot Mobile Frozen Tables Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make dense Big Snapshot tables usable on mobile by allowing horizontal scrolling while keeping the identifying Symbol/Sector/Index column frozen.

**Architecture:** Add a focused snapshot table utility component that provides a horizontally scrollable shell and sticky first-column class names. Migrate only Big Snapshot tables with important horizontally-comparable data; desktop behavior stays visually equivalent.

**Tech Stack:** React, TypeScript, Tailwind utility classes, Playwright mobile smoke tests.

---

### Task 1: Regression Test

**Files:**
- Modify: `frontend/tests/smoke-mobile.spec.ts`

- [ ] **Step 1: Add a mobile Big Snapshot sticky-column test**

Add a test that opens `/snapshot`, finds the main frozen snapshot tables, scrolls them horizontally, and asserts the first sticky cell keeps the same x-position.

- [ ] **Step 2: Run the test and verify it fails**

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts -g "keeps Big Snapshot identity columns frozen"`
Expected: FAIL because the current mobile snapshot tables either hide many columns or lack the shared scroll/freeze markers.

### Task 2: Shared Table Shell

**Files:**
- Create: `frontend/src/components/snapshot/atoms/SnapshotScrollTable.tsx`

- [ ] **Step 1: Create `SnapshotScrollTable`**

Expose `SnapshotScrollTable`, `snapshotStickyHeaderClass`, and `snapshotStickyCellClass`. The wrapper owns `overflow-x-auto`, `data-snapshot-scroll-table`, and a small right-side shadow hint on sticky cells.

- [ ] **Step 2: Run the regression test**

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts -g "keeps Big Snapshot identity columns frozen"`
Expected: still FAIL until tables use the wrapper.

### Task 3: Migrate Important Snapshot Tables

**Files:**
- Modify: `frontend/src/components/snapshot/Top10MarketCap.tsx`
- Modify: `frontend/src/components/snapshot/Q1EarningsPulse.tsx`
- Modify: `frontend/src/components/snapshot/SectorDetailBlock.tsx`
- Modify: `frontend/src/components/snapshot/ICBL3SectorTable.tsx`
- Modify: `frontend/src/components/snapshot/MarketIndexReturns.tsx`

- [ ] **Step 1: Wrap each dense table in `SnapshotScrollTable`**

Set table `minWidth` per table and remove mobile-only hiding from columns that should be horizontally inspectable.

- [ ] **Step 2: Apply sticky classes to first header and first body cells**

Use symbol sticky cells for company tables, sector sticky cells for sector table, and index sticky cells for index returns.

- [ ] **Step 3: Run regression test and full smoke**

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts -g "keeps Big Snapshot identity columns frozen"`
Expected: PASS.

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts`
Expected: PASS.

### Task 4: Verification

**Files:**
- No new files.

- [ ] **Step 1: Run frontend verification**

Run: `npm.cmd run build`
Expected: exit 0.

Run: `npm.cmd test`
Expected: all frontend unit tests pass.

Run: `npm.cmd run lint`
Expected: exit 0.

- [ ] **Step 2: Run desktop smoke**

Run: `npx.cmd playwright test tests/smoke-desktop-critical.spec.ts`
Expected: PASS, confirming desktop remains intact.
