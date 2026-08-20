# Mobile Market VN30 Scanner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the underpowered mobile Market experience with a VN30-first scanner table that supports filtering and frozen symbol identity.

**Architecture:** Hide unfinished Watchlist entry points on mobile, make Market default to VN30, and add a mobile scanner table component that shares the existing stock dataset model. Desktop Market remains unchanged.

**Tech Stack:** React, TypeScript, Vite, Playwright mobile smoke tests, existing Django stock API.

---

### Task 1: Regression Test

**Files:**
- Modify: `frontend/tests/smoke-mobile.spec.ts`

- [ ] **Step 1: Add mobile Market scanner test**

Add a Playwright test that opens `/market?view=market`, verifies no Watchlist tab is shown in the main mobile navigation, verifies the selected universe defaults to `VN30`, scrolls the scanner horizontally, and asserts the first symbol cell stays fixed.

- [ ] **Step 2: Run the test to verify RED**

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts -g "renders Market as a VN30 frozen scanner"`
Expected: FAIL because current Market mobile still shows Watchlist and row-list UI.

### Task 2: Mobile Scanner Table

**Files:**
- Create: `frontend/src/components/screener/StockMobileScannerTable.tsx`
- Modify: `frontend/src/pages/MarketPage.tsx`
- Modify: `frontend/src/components/layout/MobileBottomTabs.tsx`
- Modify: `frontend/src/lib/navigation/mobileRoutes.ts`

- [ ] **Step 1: Create scanner table**

Create a mobile-only horizontally scrollable table with sticky symbol column and columns for `1D`, `5D`, `Market Cap`, `Trade Value`, `Turnover`, `FF Turnover`, `P/E`, `P/B`, and `ROE`.

- [ ] **Step 2: Wire Market mobile**

Default mobile market view to `VN30`, hide Watchlist controls, render `StockMobileScannerTable` instead of `StockMobileList`, and keep desktop behavior unchanged.

- [ ] **Step 3: Hide Watchlist from mobile bottom tabs**

Remove the Watchlist tab from mobile bottom navigation and make `/market` active as Market.

### Task 3: Verification

**Files:**
- No new files.

- [ ] **Step 1: Run targeted and full checks**

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts -g "renders Market as a VN30 frozen scanner"`
Expected: PASS.

Run: `npx.cmd playwright test tests/smoke-mobile.spec.ts`
Expected: PASS.

Run: `npm.cmd run build`
Expected: exit 0.

Run: `npm.cmd test`
Expected: all frontend unit tests pass.

Run: `npm.cmd run lint`
Expected: exit 0.

Run: `npx.cmd playwright test tests/smoke-desktop-critical.spec.ts`
Expected: PASS.
