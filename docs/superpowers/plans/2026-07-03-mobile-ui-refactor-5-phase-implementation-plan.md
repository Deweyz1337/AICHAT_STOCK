# Mobile UI Refactor 5-Phase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the mobile UI refactor described in `docs/superpowers/specs/2026-07-03-mobile-ui-refactor-design.md`, covering Phase 0 foundations plus the five product phases: shell/navigation, market list, screener filters, company/chart workflow, and statistics/snapshot mobile patterns.

**Architecture:** Keep desktop as the reference experience. Extract shared data and state models before adding mobile presentations. Use CSS-first responsive behavior, shared viewport hooks, and one Drawer/Vaul-based mobile sheet primitive across mobile flows.

**Tech Stack:** React 19, TypeScript, Vite, React Router, Zustand, TanStack Query, react-window, lightweight-charts, vaul, Radix UI, lucide-react, Playwright, Node `tsx` tests.

---

## Source Documents

- Spec: `docs/superpowers/specs/2026-07-03-mobile-ui-refactor-design.md`
- Frontend root: `frontend/`
- Existing unit-style tests: `frontend/tests/*.test.ts`

## Phase Structure

This plan includes Phase 0 as a required prerequisite, then the five product phases:

- Phase 0: Foundations and QA harness.
- Phase 1: Mobile shell, 4-tab navigation, More sheet, search overlay.
- Phase 2: Shared stock dataset model and Market mobile list.
- Phase 3: Screener mobile filters.
- Phase 4: Company detail and chart mobile workflow.
- Phase 5: Statistics and Snapshot mobile patterns.

Phase 4 is intentionally split into 4a, 4b, and 4c inside this plan.

## Global Rules

- Do not skip Phase 0.
- Do not begin a phase until the previous phase passes its verification gate.
- Preserve desktop behavior after every shared refactor.
- Keep mobile-only presentation behind viewport/input contracts, not direct `window.innerWidth` checks in render paths.
- Do not implement post-launch gestures in this pass: pull-to-refresh, stock-row swipe actions, optional mobile table mode.
- Use `apply_patch` for manual file edits.
- Commit after each phase passes verification.

## PC Web Impact Assessment

This plan can affect PC web because several tasks refactor shared files. The intended outcome is no unintended PC visual or behavioral change, but the risk is real and must be managed explicitly.

| Area | PC Risk | Why It Can Affect PC | Mandatory Guardrail |
|------|---------|----------------------|---------------------|
| App shell | Medium | `TerminalLayout`, `TerminalHeader`, and global CSS are shared by desktop and mobile. | Desktop shell smoke before and after Phase 0 and Phase 1. |
| Market table | High | `StockTable` extraction changes shared fetch, normalization, sort, export, and rendering paths. | Desktop Market screenshot plus sort/header/column-picker smoke after Phase 2. |
| Screener | High | `Screener`, `FilterWorkbench`, `filterStore`, and `useStockDataset` are shared. | Desktop Screener filter and result-count smoke after Phase 3. |
| Company detail/chart | Very High | `CompanyDetail` and `CandleVolumeChart` are large shared surfaces. | Phase 4 must be split into 4a/4b/4c; run desktop Company and Chart smoke after each sub-phase. |
| Statistics/Snapshot | Medium | Mobile presentation changes touch existing tabs and snapshot components. | Desktop Statistics and Snapshot tab smoke after Phase 5. |

PC protection rule:

- If a phase changes a shared file, run desktop smoke before the first edit and after the phase. Compare screenshots in `frontend/output/playwright/desktop/`.
- If a PC-visible change is intentional, record it in the phase notes before committing.
- If a PC-visible change is not intentional, stop the phase and fix or revert the specific change.
- Mobile-specific UI must be hidden behind `md:hidden`, `hidden md:*`, `useViewportMode().isMobile`, or `useViewportMode().isTouch`. Do not place mobile-only UI in an always-visible desktop tree.
- Shared model extraction must be protected by unit tests and by desktop route smoke. Route smoke alone is not enough for high-risk shared refactors.
- Add stable `data-testid` attributes to new mobile-only and preserved desktop-critical surfaces when they are needed by desktop-critical smoke tests. Prefer test ids over translated text selectors.

## Global Verification Commands

Run these from repository root unless a command starts with `cd frontend`.

```bash
cd frontend && npm run build
cd frontend && npm test
cd frontend && npm run lint
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:desktop:critical
cd frontend && npm run test:smoke:mobile
```

Expected after each phase:

- Build exits 0.
- Tests exit 0.
- Lint exits 0, or the phase notes document unchanged pre-existing lint failures with command output.
- Desktop, desktop-critical, and mobile smoke tests exit 0.
- Bundle comparison is recorded against `frontend/output/bundle-baseline.json`.

## File Structure Map

### Existing Files To Modify

- `frontend/package.json` - add test, smoke, and bundle scripts.
- `frontend/package-lock.json` - updated when adding `@playwright/test`.
- `frontend/index.html` - add `viewport-fit=cover`.
- `frontend/src/index.css` - mobile tokens, safe-area utilities, dynamic viewport helpers, reduced-motion helpers.
- `frontend/src/App.tsx` - loading shell viewport sizing if needed.
- `frontend/src/components/auth/ProtectedRoute.tsx` - loading shell viewport sizing if needed.
- `frontend/src/components/layout/TerminalLayout.tsx` - replace `h-screen` with dynamic viewport shell.
- `frontend/src/components/layout/TerminalHeader.tsx` - mobile header controls and search trigger.
- `frontend/src/components/layout/MobileBottomTabs.tsx` - reduce to 4 tabs and query-aware active state.
- `frontend/src/components/ui/ui/drawer.tsx` - base primitive for mobile sheet behavior if a wrapper is not enough.
- `frontend/src/components/ui/ui/sidebar.tsx` - migrate away from duplicate `use-mobile`.
- `frontend/src/pages/Login.tsx` - tap/click language menu and viewport fixes.
- `frontend/src/pages/Register.tsx` - tap/click language menu and viewport fixes.
- `frontend/src/pages/ForgotPassword.tsx` - viewport fixes if needed.
- `frontend/src/pages/MarketPage.tsx` - market view query state and mobile list.
- `frontend/src/pages/Screener.tsx` - mobile filter sheet and mobile results presentation.
- `frontend/src/components/screener/StockTable.tsx` - extract shared stock model and keep desktop table compatibility.
- `frontend/src/components/screener/FilterWorkbench.tsx` - extract reusable filter metadata only.
- `frontend/src/components/screener/ICBFilterDropdown.tsx` - keep desktop cascade; share ICB data helpers if useful.
- `frontend/src/lib/store/filterStore.ts` - add selector/reset helpers only when the current API lacks the needed primitive, while preserving current API.
- `frontend/src/pages/CompanyDetail.tsx` - state extraction, chart mobile controls, section split.
- `frontend/src/components/company/CandleVolumeChart.tsx` - touch interaction and viewport cleanup.
- `frontend/src/pages/StatisticsPage.tsx` - mobile tab selector.
- `frontend/src/components/statistics/FootprintTab.tsx` - mobile presentation and tap detail.
- `frontend/src/components/statistics/FactorICTab.tsx` - mobile presentation and tap detail.
- `frontend/src/components/statistics/MoneyFlowTab.tsx` - mobile presentation and tooltip replacement.
- `frontend/src/components/statistics/MicrostructureTab.tsx` - mobile presentation.
- `frontend/src/components/statistics/DerivativesTab.tsx` - mobile presentation.
- `frontend/src/pages/BigSnapshotPage.tsx` - mobile summary/overflow fixes.
- `frontend/src/components/snapshot/*` - mobile summary/overflow fixes only where necessary.

### New Files To Create

- `frontend/playwright.config.ts`
- `frontend/tests/run-all.ts`
- `frontend/tests/smoke-desktop.spec.ts`
- `frontend/tests/smoke-desktop-critical.spec.ts`
- `frontend/tests/smoke-mobile.spec.ts`
- `frontend/tests/mobileRoutes.test.ts`
- `frontend/tests/stockDisplayModel.test.ts`
- `frontend/tests/mobileFilterModel.test.ts`
- `frontend/tests/companyTabs.test.ts`
- `frontend/scripts/record-bundle-baseline.ts`
- `frontend/scripts/compare-bundle-baseline.ts`
- `frontend/src/lib/hooks/useViewportMode.ts`
- `frontend/src/lib/navigation/mobileRoutes.ts`
- `frontend/src/components/ui/mobile/MobileSheet.tsx`
- `frontend/src/components/layout/MobileMoreSheet.tsx`
- `frontend/src/components/layout/MobileSearchOverlay.tsx`
- `frontend/src/components/screener/useStockDataset.ts`
- `frontend/src/components/screener/stockDisplayModel.ts`
- `frontend/src/components/screener/StockDesktopTable.tsx`
- `frontend/src/components/screener/StockMobileList.tsx`
- `frontend/src/components/screener/StockMobileRow.tsx`
- `frontend/src/components/screener/MobileSortSheet.tsx`
- `frontend/src/components/screener/MobileFilterSheet.tsx`
- `frontend/src/components/screener/MobileICBDrilldown.tsx`
- `frontend/src/pages/company/useCompanyData.ts`
- `frontend/src/pages/company/useCompanyChartState.ts`
- `frontend/src/pages/company/useCompanyTabs.ts`
- `frontend/src/pages/company/companyTabsModel.ts`
- `frontend/src/pages/company/CompanyHeader.tsx`
- `frontend/src/pages/company/CompanyTabBar.tsx`
- `frontend/src/pages/company/CompanyChartSection.tsx`
- `frontend/src/pages/company/CompanyFundamentalSection.tsx`
- `frontend/src/pages/company/CompanyFinancialsSection.tsx`
- `frontend/src/pages/company/CompanyHealthSection.tsx`
- `frontend/src/pages/company/CompanyProfileSection.tsx`
- `frontend/src/pages/company/CompanyDividendsSection.tsx`
- `frontend/src/pages/company/CompanyEventsSection.tsx`
- `frontend/src/components/company/chart/MobileChartToolbar.tsx`
- `frontend/src/components/company/chart/MobileIndicatorSheet.tsx`
- `frontend/src/components/company/chart/MobileDrawingSheet.tsx`
- `frontend/src/components/company/chart/MobileChartSidebarDrawer.tsx`
- `frontend/src/components/statistics/MobileStatisticsTabs.tsx`
- `frontend/src/components/statistics/MobileRankingList.tsx`

---

## Phase 0: Foundations And QA Harness

### Task 0.1: Add Unified Test Runner

**Files:**
- Create: `frontend/tests/run-all.ts`
- Modify: `frontend/package.json`

- [ ] **Step 1: Create the runner**

Create `frontend/tests/run-all.ts`:

```ts
import { readdirSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const testsDir = new URL(".", import.meta.url);
const testFiles = readdirSync(testsDir)
  .filter((file) => file.endsWith(".test.ts") && file !== "run-all.test.ts")
  .sort();

for (const file of testFiles) {
  await import(pathToFileURL(join(testsDir.pathname, file)).href);
}

console.log(`ran ${testFiles.length} frontend test files`);
```

- [ ] **Step 2: Wire `npm test`**

Modify `frontend/package.json` scripts:

```json
"test": "tsx tests/run-all.ts",
"test:unit": "tsx tests/run-all.ts"
```

- [ ] **Step 3: Run tests**

Run:

```bash
cd frontend && npm test
```

Expected: all existing test files run, output includes `ran 7 frontend test files`, command exits 0.

- [ ] **Step 4: Commit**

```bash
git add frontend/package.json frontend/tests/run-all.ts
git commit -m "test: run all frontend tests"
```

### Task 0.2: Add Viewport Mode Contract

**Files:**
- Create: `frontend/src/lib/hooks/useViewportMode.ts`
- Modify: `frontend/src/lib/hooks/useIsMobile.ts`
- Modify: `frontend/src/components/ui/ui/sidebar.tsx`
- Delete: `frontend/src/components/ui/ui/use-mobile.ts`

- [ ] **Step 1: Create viewport hook**

Create `frontend/src/lib/hooks/useViewportMode.ts`:

```ts
import { useEffect, useState } from "react";

export interface ViewportMode {
  isMobile: boolean;
  isSmallPhone: boolean;
  isTouch: boolean;
  canHover: boolean;
}

const QUERIES = {
  mobile: "(max-width: 767px)",
  smallPhone: "(max-width: 389px)",
  touch: "(pointer: coarse)",
  hover: "(hover: hover)",
};

function readViewportMode(): ViewportMode {
  if (typeof window === "undefined") {
    return { isMobile: false, isSmallPhone: false, isTouch: false, canHover: true };
  }

  return {
    isMobile: window.matchMedia(QUERIES.mobile).matches,
    isSmallPhone: window.matchMedia(QUERIES.smallPhone).matches,
    isTouch: window.matchMedia(QUERIES.touch).matches,
    canHover: window.matchMedia(QUERIES.hover).matches,
  };
}

export function useViewportMode(): ViewportMode {
  const [mode, setMode] = useState<ViewportMode>(() => readViewportMode());

  useEffect(() => {
    if (typeof window === "undefined") return;

    const mediaQueries = Object.values(QUERIES).map((query) => window.matchMedia(query));
    const onChange = () => setMode(readViewportMode());

    mediaQueries.forEach((mql) => mql.addEventListener("change", onChange));
    onChange();

    return () => {
      mediaQueries.forEach((mql) => mql.removeEventListener("change", onChange));
    };
  }, []);

  return mode;
}
```

- [ ] **Step 2: Keep `useIsMobile` as compatibility wrapper**

Update `frontend/src/lib/hooks/useIsMobile.ts`:

```ts
import { useViewportMode } from "./useViewportMode";

export function useIsMobile(): boolean {
  return useViewportMode().isMobile;
}
```

- [ ] **Step 3: Migrate sidebar import**

In `frontend/src/components/ui/ui/sidebar.tsx`, replace:

```ts
import { useIsMobile } from "./use-mobile";
```

with:

```ts
import { useIsMobile } from "../../../lib/hooks/useIsMobile";
```

- [ ] **Step 4: Delete duplicate hook**

Delete:

```text
frontend/src/components/ui/ui/use-mobile.ts
```

- [ ] **Step 5: Verify no duplicate imports remain**

Run:

```bash
rg -n "use-mobile|components/ui/ui/use-mobile" frontend/src
```

Expected: no matches.

- [ ] **Step 6: Build**

Run:

```bash
cd frontend && npm run build
```

Expected: exits 0.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/lib/hooks/useViewportMode.ts frontend/src/lib/hooks/useIsMobile.ts frontend/src/components/ui/ui/sidebar.tsx frontend/src/components/ui/ui/use-mobile.ts
git commit -m "refactor: consolidate viewport hooks"
```

### Task 0.3: Add Mobile CSS Foundations

**Files:**
- Modify: `frontend/index.html`
- Modify: `frontend/src/index.css`
- Modify: `frontend/src/components/layout/TerminalLayout.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/auth/ProtectedRoute.tsx`

- [ ] **Step 1: Add `viewport-fit=cover`**

In `frontend/index.html`, ensure the viewport meta is:

```html
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
```

- [ ] **Step 2: Add CSS utilities**

Append these utilities near the shared utility section in `frontend/src/index.css`:

```css
@layer utilities {
  .min-h-app-dvh {
    min-height: 100dvh;
  }

  .h-app-dvh {
    height: 100dvh;
  }

  .pb-safe {
    padding-bottom: env(safe-area-inset-bottom);
  }

  .pt-safe {
    padding-top: env(safe-area-inset-top);
  }

  .mobile-touch-target {
    min-width: 44px;
    min-height: 44px;
  }

  .mobile-touch-target-primary {
    min-width: 48px;
    min-height: 48px;
  }

  .mobile-sheet-handle {
    width: 36px;
    height: 4px;
    border-radius: 9999px;
  }

  .text-mobile-data-primary {
    font-family: "JetBrains Mono", monospace;
    font-size: 13px;
    font-weight: 500;
    line-height: 18px;
  }

  .text-mobile-data-secondary {
    font-family: "JetBrains Mono", monospace;
    font-size: 11px;
    font-weight: 400;
    line-height: 14px;
  }

  .text-mobile-label {
    font-family: Inter, sans-serif;
    font-size: 14px;
    font-weight: 400;
    line-height: 20px;
  }

  .text-mobile-heading {
    font-family: Inter, sans-serif;
    font-size: 16px;
    font-weight: 700;
    line-height: 22px;
  }

  .text-mobile-tab {
    font-family: Inter, sans-serif;
    font-size: 12px;
    font-weight: 500;
    line-height: 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
    transition-duration: 0.01ms !important;
  }
}
```

- [ ] **Step 3: Update app shell height**

In `frontend/src/components/layout/TerminalLayout.tsx`, replace `h-screen` with `h-app-dvh`:

```tsx
<div className="flex h-app-dvh flex-col overflow-hidden bg-background">
```

- [ ] **Step 4: Update loading shells**

Replace loading-shell `h-screen` with `h-app-dvh` in:

```text
frontend/src/App.tsx
frontend/src/components/auth/ProtectedRoute.tsx
```

- [ ] **Step 5: Verify viewport references**

Run:

```bash
rg -n "h-screen|100vh" frontend/src frontend/index.html
```

Expected: no `h-screen` in app shell/loading shells. Remaining `100vh` references must be listed in the phase notes with owner and reason.

- [ ] **Step 6: Commit**

```bash
git add frontend/index.html frontend/src/index.css frontend/src/components/layout/TerminalLayout.tsx frontend/src/App.tsx frontend/src/components/auth/ProtectedRoute.tsx
git commit -m "style: add mobile viewport foundations"
```

### Task 0.4: Add Shared Mobile Sheet Wrapper

**Files:**
- Create: `frontend/src/components/ui/mobile/MobileSheet.tsx`
- Modify: `frontend/src/components/ui/ui/drawer.tsx` only if wrapper props cannot reach required behavior.

- [ ] **Step 1: Create wrapper component**

Create `frontend/src/components/ui/mobile/MobileSheet.tsx`:

```tsx
import type { ReactNode } from "react";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from "../ui/drawer";

interface MobileSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  snapPoints?: Array<number | string>;
  activeSnapPoint?: number | string | null;
  setActiveSnapPoint?: (snapPoint: number | string | null) => void;
}

export function MobileSheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  snapPoints = ["50%", "85%"],
  activeSnapPoint,
  setActiveSnapPoint,
}: MobileSheetProps) {
  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      snapPoints={snapPoints}
      activeSnapPoint={activeSnapPoint}
      setActiveSnapPoint={setActiveSnapPoint}
    >
      <DrawerContent className="max-h-[85dvh] border-[#2a2a2a] bg-[#111313] pb-safe text-foreground">
        <div className="mobile-sheet-handle mx-auto mt-3 bg-[#5f5f5f]" aria-hidden="true" />
        <DrawerHeader>
          <DrawerTitle>{title}</DrawerTitle>
          {description ? <DrawerDescription>{description}</DrawerDescription> : null}
        </DrawerHeader>
        <div className="min-h-0 flex-1 overflow-auto px-4 pb-4">{children}</div>
      </DrawerContent>
    </Drawer>
  );
}
```

- [ ] **Step 2: Build**

Run:

```bash
cd frontend && npm run build
```

Expected: TypeScript accepts Vaul snap point props. If the local wrapper type rejects these props, extend `Drawer` props in `frontend/src/components/ui/ui/drawer.tsx` by preserving `React.ComponentProps<typeof DrawerPrimitive.Root>`.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/ui/mobile/MobileSheet.tsx frontend/src/components/ui/ui/drawer.tsx
git commit -m "feat: add shared mobile sheet primitive"
```

### Task 0.5: Add Playwright Smoke Harness

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`
- Create: `frontend/playwright.config.ts`
- Create: `frontend/tests/smoke-desktop.spec.ts`
- Create: `frontend/tests/smoke-desktop-critical.spec.ts`
- Create: `frontend/tests/smoke-mobile.spec.ts`

- [ ] **Step 1: Install Playwright test package**

Run:

```bash
cd frontend && npm install -D @playwright/test
```

Expected: `frontend/package.json` and `frontend/package-lock.json` update.

- [ ] **Step 2: Add scripts**

Add scripts in `frontend/package.json`:

```json
"test:smoke:desktop": "playwright test tests/smoke-desktop.spec.ts",
"test:smoke:desktop:critical": "playwright test tests/smoke-desktop-critical.spec.ts",
"test:smoke:mobile": "playwright test tests/smoke-mobile.spec.ts"
```

- [ ] **Step 3: Create config**

Create `frontend/playwright.config.ts`:

```ts
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
  },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
```

- [ ] **Step 4: Create desktop smoke**

Create `frontend/tests/smoke-desktop.spec.ts`:

```ts
import { expect, test } from "@playwright/test";

const routes = ["/market", "/screener", "/stocks/FPT", "/statistics", "/snapshot", "/policy"];

test.describe("desktop smoke", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  for (const route of routes) {
    test(`renders ${route}`, async ({ page }) => {
      await page.goto(route);
      await expect(page.locator("body")).toBeVisible();
      await expect(page.locator("header")).toBeVisible();
      await page.screenshot({
        path: `output/playwright/desktop/${route.replaceAll("/", "_").replaceAll("?", "_") || "home"}.png`,
        fullPage: true,
      });
    });
  }
});
```

- [ ] **Step 5: Create desktop critical smoke**

Create `frontend/tests/smoke-desktop-critical.spec.ts`:

```ts
import { expect, test, type Page } from "@playwright/test";

async function expectNoHorizontalOverflow(page: Page) {
  const horizontalOverflow = await page.evaluate(() => {
    const root = document.documentElement;
    return root.scrollWidth - root.clientWidth;
  });
  expect(horizontalOverflow).toBeLessThanOrEqual(2);
}

test.describe("desktop critical smoke", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("desktop shell keeps desktop header and hides mobile chrome", async ({ page }) => {
    await page.goto("/market");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.locator("header nav").first()).toBeVisible();

    const headerHeight = await page.locator("header").evaluate((element) =>
      Math.round(element.getBoundingClientRect().height),
    );
    expect(headerHeight).toBeGreaterThanOrEqual(36);
    expect(headerHeight).toBeLessThanOrEqual(48);

    const visibleMobileNavCount = await page
      .locator('nav[aria-label="Main navigation"]')
      .evaluateAll((nodes) =>
        nodes.filter((node) => {
          const element = node as HTMLElement;
          const style = window.getComputedStyle(element);
          const rect = element.getBoundingClientRect();
          return style.display !== "none" && style.visibility !== "hidden" && rect.height > 0;
        }).length,
      );

    expect(visibleMobileNavCount).toBe(0);
    await expectNoHorizontalOverflow(page);
  });

  test("desktop core routes keep shell visible", async ({ page }) => {
    for (const route of ["/market", "/screener", "/stocks/FPT", "/statistics", "/snapshot", "/policy"]) {
      await page.goto(route);
      await expect(page.locator("header")).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
```

- [ ] **Step 6: Create mobile smoke**

Create `frontend/tests/smoke-mobile.spec.ts`:

```ts
import { expect, test } from "@playwright/test";

const routes = ["/market?view=watchlist", "/market?view=market", "/screener", "/stocks/FPT", "/statistics"];

test.describe("mobile smoke", () => {
  test.use({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });

  for (const route of routes) {
    test(`renders ${route}`, async ({ page }) => {
      await page.goto(route);
      await expect(page.locator("body")).toBeVisible();
      await expect(page.locator("header")).toBeVisible();

      const horizontalOverflow = await page.evaluate(() => {
        const root = document.documentElement;
        return root.scrollWidth - root.clientWidth;
      });
      expect(horizontalOverflow).toBeLessThanOrEqual(2);

      await page.screenshot({
        path: `output/playwright/mobile/${route.replaceAll("/", "_").replaceAll("?", "_").replaceAll("=", "_") || "home"}.png`,
        fullPage: true,
      });
    });
  }
});
```

- [ ] **Step 7: Run smoke tests**

Run:

```bash
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:desktop:critical
cd frontend && npm run test:smoke:mobile
```

Expected: all commands exit 0. If backend data is unavailable, route shells still render and screenshots are captured.

- [ ] **Step 8: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/playwright.config.ts frontend/tests/smoke-desktop.spec.ts frontend/tests/smoke-desktop-critical.spec.ts frontend/tests/smoke-mobile.spec.ts
git commit -m "test: add mobile and desktop smoke harness"
```

### Task 0.6: Add Bundle Baseline Scripts

**Files:**
- Create: `frontend/scripts/record-bundle-baseline.ts`
- Create: `frontend/scripts/compare-bundle-baseline.ts`
- Modify: `frontend/package.json`

- [ ] **Step 1: Create baseline recorder**

Create `frontend/scripts/record-bundle-baseline.ts`:

```ts
import { gzipSync } from "node:zlib";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const distAssets = join(process.cwd(), "dist", "assets");
const outputDir = join(process.cwd(), "output");
const outputPath = join(outputDir, "bundle-baseline.json");

const assets = readdirSync(distAssets)
  .filter((file) => file.endsWith(".js"))
  .sort()
  .map((file) => {
    const content = readFileSync(join(distAssets, file));
    return {
      file: `assets/${file}`,
      bytes: content.length,
      gzipBytes: gzipSync(content).length,
    };
  });

mkdirSync(outputDir, { recursive: true });
writeFileSync(
  outputPath,
  JSON.stringify(
    {
      createdAt: new Date().toISOString(),
      buildCommand: "npm run build",
      assets,
      totalJsGzipBytes: assets.reduce((sum, asset) => sum + asset.gzipBytes, 0),
    },
    null,
    2,
  ),
);

console.log(`wrote ${outputPath}`);
```

- [ ] **Step 2: Create comparison script**

Create `frontend/scripts/compare-bundle-baseline.ts`:

```ts
import { gzipSync } from "node:zlib";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

interface BundleAsset {
  file: string;
  bytes: number;
  gzipBytes: number;
}

interface BundleBaseline {
  totalJsGzipBytes: number;
  assets: BundleAsset[];
}

const baselinePath = join(process.cwd(), "output", "bundle-baseline.json");
const distAssets = join(process.cwd(), "dist", "assets");

if (!existsSync(baselinePath)) {
  throw new Error("Missing output/bundle-baseline.json. Run npm run bundle:baseline after a production build.");
}

const baseline = JSON.parse(readFileSync(baselinePath, "utf8")) as BundleBaseline;
const currentAssets = readdirSync(distAssets)
  .filter((file) => file.endsWith(".js"))
  .sort()
  .map((file) => {
    const content = readFileSync(join(distAssets, file));
    return {
      file: `assets/${file}`,
      bytes: content.length,
      gzipBytes: gzipSync(content).length,
    };
  });

const currentTotal = currentAssets.reduce((sum, asset) => sum + asset.gzipBytes, 0);
const delta = currentTotal - baseline.totalJsGzipBytes;

console.log(JSON.stringify({ baseline: baseline.totalJsGzipBytes, current: currentTotal, delta }, null, 2));
```

- [ ] **Step 3: Add scripts**

Add to `frontend/package.json`:

```json
"bundle:baseline": "tsx scripts/record-bundle-baseline.ts",
"bundle:compare": "tsx scripts/compare-bundle-baseline.ts"
```

- [ ] **Step 4: Record baseline**

Run:

```bash
cd frontend && npm run build && npm run bundle:baseline
```

Expected: `frontend/output/bundle-baseline.json` exists and includes `totalJsGzipBytes`.

- [ ] **Step 5: Commit**

```bash
git add frontend/package.json frontend/scripts/record-bundle-baseline.ts frontend/scripts/compare-bundle-baseline.ts frontend/output/bundle-baseline.json
git commit -m "chore: record frontend bundle baseline"
```

### Phase 0 Verification Gate

- [ ] Run:

```bash
cd frontend && npm run build
cd frontend && npm test
cd frontend && npm run lint
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:desktop:critical
cd frontend && npm run test:smoke:mobile
cd frontend && npm run bundle:compare
```

Expected: all commands exit 0. If lint has pre-existing failures, capture output before and after Phase 0 and confirm no new failures.

---

## Phase 1: Mobile Shell And Navigation

### Task 1.1: Add Mobile Route Helpers

**Files:**
- Create: `frontend/src/lib/navigation/mobileRoutes.ts`
- Create: `frontend/tests/mobileRoutes.test.ts`
- Modify: `frontend/tests/run-all.ts` automatically discovers the new test.

- [ ] **Step 1: Write route helper test**

Create `frontend/tests/mobileRoutes.test.ts`:

```ts
import assert from "node:assert/strict";
import {
  getMarketViewFromSearch,
  getMobileMainTab,
  marketHref,
  type MarketView,
} from "../src/lib/navigation/mobileRoutes";

assert.equal(getMarketViewFromSearch("?view=watchlist"), "watchlist");
assert.equal(getMarketViewFromSearch("?view=market"), "market");
assert.equal(getMarketViewFromSearch("?view=bad"), null);

assert.equal(marketHref("watchlist"), "/market?view=watchlist");
assert.equal(marketHref("market"), "/market?view=market");

const routes: Array<[string, string, MarketView | null]> = [
  ["/market", "?view=watchlist", "watchlist"],
  ["/market", "?view=market", "market"],
  ["/screener", "", "screener"],
  ["/statistics", "", "more"],
  ["/macro", "", "more"],
  ["/snapshot", "", "more"],
  ["/policy", "", "more"],
  ["/about", "", "more"],
  ["/profile", "", "more"],
  ["/login", "", "more"],
  ["/stocks/FPT", "", null],
];

for (const [pathname, search, expected] of routes) {
  assert.equal(getMobileMainTab(pathname, search), expected);
}

console.log("mobileRoutes tests passed");
```

- [ ] **Step 2: Run test and see failure**

Run:

```bash
cd frontend && npx tsx tests/mobileRoutes.test.ts
```

Expected: fails because `frontend/src/lib/navigation/mobileRoutes.ts` does not exist.

- [ ] **Step 3: Implement route helpers**

Create `frontend/src/lib/navigation/mobileRoutes.ts`:

```ts
export type MarketView = "watchlist" | "market";
export type MobileMainTab = MarketView | "screener" | "more" | null;

const MORE_PATHS = new Set([
  "/statistics",
  "/macro",
  "/snapshot",
  "/policy",
  "/about",
  "/profile",
  "/login",
  "/register",
]);

export function getMarketViewFromSearch(search: string): MarketView | null {
  const view = new URLSearchParams(search).get("view");
  return view === "watchlist" || view === "market" ? view : null;
}

export function marketHref(view: MarketView): string {
  return `/market?view=${view}`;
}

export function getMobileMainTab(pathname: string, search: string): MobileMainTab {
  if (pathname === "/market" || pathname === "/") {
    return getMarketViewFromSearch(search) ?? "market";
  }
  if (pathname === "/screener") return "screener";
  if (MORE_PATHS.has(pathname)) return "more";
  return null;
}
```

- [ ] **Step 4: Run test and pass**

Run:

```bash
cd frontend && npx tsx tests/mobileRoutes.test.ts
```

Expected: `mobileRoutes tests passed`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/navigation/mobileRoutes.ts frontend/tests/mobileRoutes.test.ts
git commit -m "feat: add mobile route helpers"
```

### Task 1.2: Refactor Bottom Tabs To Four Items

**Files:**
- Modify: `frontend/src/components/layout/MobileBottomTabs.tsx`

- [ ] **Step 1: Replace eight-tab model**

Use the route helpers from Task 1.1. The visible tabs must be:

```ts
[
  { id: "watchlist", to: marketHref("watchlist"), label: "Watchlist", icon: Star },
  { id: "market", to: marketHref("market"), label: t("nav.market", language) || "Market", icon: BarChart3 },
  { id: "screener", to: "/screener", label: t("nav.screener", language) || "Screener", icon: SlidersHorizontal },
  { id: "more", label: "More", icon: Menu },
]
```

The `more` item opens `MobileMoreSheet` instead of navigating.

- [ ] **Step 2: Add accessibility**

Use:

```tsx
<nav
  role="navigation"
  aria-label="Main navigation"
  className="h-[64px] border-t border-[#2a2a2a] bg-[#0c0f0f] pb-safe md:hidden"
>
```

For active link tabs:

```tsx
aria-current={isActive ? "page" : undefined}
```

For the More button:

```tsx
aria-expanded={isMoreOpen}
aria-controls="mobile-more-sheet"
```

- [ ] **Step 3: Ensure target size**

Each tab/button class must include:

```text
mobile-touch-target flex flex-1 flex-col items-center justify-center
```

- [ ] **Step 4: Verify mobile smoke**

Run:

```bash
cd frontend && npm run test:smoke:mobile
```

Expected: mobile smoke passes and screenshots show exactly four bottom tabs.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/layout/MobileBottomTabs.tsx
git commit -m "feat: simplify mobile bottom navigation"
```

### Task 1.3: Add Mobile More Sheet

**Files:**
- Create: `frontend/src/components/layout/MobileMoreSheet.tsx`
- Modify: `frontend/src/components/layout/MobileBottomTabs.tsx`

- [ ] **Step 1: Create More sheet**

Create `frontend/src/components/layout/MobileMoreSheet.tsx` with these sections:

```tsx
const analysisLinks = [
  { to: "/statistics", labelKey: "nav.statistics", fallback: "Statistics", icon: PieChart },
  { to: "/macro", labelKey: "nav.macro", fallback: "Macro", icon: Globe },
  { to: "/snapshot", labelKey: "nav.bigSnapshot", fallback: "Big Snapshot", icon: LayoutGrid },
];

const referenceLinks = [
  { to: "/policy", labelKey: "nav.policy", fallback: "Policy", icon: ScrollText },
];

const accountLinks = [
  { to: "/profile", fallback: "Profile", icon: UserRound },
  { to: "/about", labelKey: "nav.aboutMe", fallback: "About", icon: UserRound },
];
```

Use `MobileSheet`:

```tsx
<MobileSheet open={open} onOpenChange={onOpenChange} title="Explore">
  <section aria-labelledby="mobile-more-analysis">
    <h3 id="mobile-more-analysis" className="px-2 text-xs font-semibold uppercase text-[#d5c4ab]">
      Analysis
    </h3>
    <div className="mt-2 grid gap-1">
      {analysisLinks.map((item) => (
        <Link key={item.to} to={item.to} className="mobile-touch-target flex items-center gap-3 px-2">
          <item.icon className="h-4 w-4" />
          <span>{item.fallback}</span>
        </Link>
      ))}
    </div>
  </section>
</MobileSheet>
```

- [ ] **Step 2: Add language and currency controls**

Move mobile access to language and currency into the Account section. Use existing stores:

```ts
useLanguageStore
useCurrencyStore
```

The controls must be tap/click buttons with `mobile-touch-target` and must not depend on hover.

- [ ] **Step 3: Wire sheet from bottom tabs**

In `MobileBottomTabs.tsx`, render:

```tsx
<MobileMoreSheet open={isMoreOpen} onOpenChange={setIsMoreOpen} />
```

- [ ] **Step 4: Smoke**

Run:

```bash
cd frontend && npm run test:smoke:mobile
```

Expected: mobile smoke passes. Manually inspect screenshot for More sheet by adding a focused Playwright interaction in the phase notes if visual confirmation is needed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/layout/MobileMoreSheet.tsx frontend/src/components/layout/MobileBottomTabs.tsx
git commit -m "feat: add mobile more sheet"
```

### Task 1.4: Add Mobile Search Overlay

**Files:**
- Create: `frontend/src/components/layout/MobileSearchOverlay.tsx`
- Modify: `frontend/src/components/layout/TerminalHeader.tsx`

- [ ] **Step 1: Create overlay**

Create `MobileSearchOverlay` with props:

```ts
interface MobileSearchOverlayProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: "navigate" | "filter";
}
```

Phase 1 behavior for `mode="navigate"`:

```ts
const term = inputValue.trim().toUpperCase();
if (term) {
  navigate(`/stocks/${term}`);
  onOpenChange(false);
}
```

Render recent tickers from:

```ts
const recentTickers = useRecentStore((state) => state.recentTickers);
```

If the store exposes a different property, use the existing recent ticker API and document the exact property in the phase note.

- [ ] **Step 2: Update mobile header**

In `TerminalHeader.tsx`:

- Hide the narrow search input on mobile using `hidden md:block` or equivalent.
- Add a mobile-only search icon button with `md:hidden mobile-touch-target`.
- Hide desktop currency/language selectors on mobile using `hidden md:block` wrappers.
- Keep desktop header behavior unchanged at `md` and above.

- [ ] **Step 3: Accessibility**

Search trigger:

```tsx
aria-label="Open search"
```

Overlay:

```tsx
role="search"
```

Escape closes the overlay.

- [ ] **Step 4: Verify**

Run:

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: all commands exit 0. Desktop screenshots show unchanged desktop search.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/layout/MobileSearchOverlay.tsx frontend/src/components/layout/TerminalHeader.tsx
git commit -m "feat: add mobile search overlay"
```

### Phase 1 Verification Gate

- [ ] Run global verification commands.
- [ ] Run `cd frontend && npm run bundle:compare`.
- [ ] Confirm mobile bottom nav has exactly 4 tabs in `output/playwright/mobile/`.
- [ ] Commit phase:

```bash
git status --short
git commit --allow-empty -m "chore: complete mobile shell phase"
```

---

## Phase 2: Stock Dataset Model And Market Mobile List

### Task 2.1: Extract Stock Display Model With Tests

**Files:**
- Create: `frontend/src/components/screener/stockDisplayModel.ts`
- Create: `frontend/tests/stockDisplayModel.test.ts`

- [ ] **Step 1: Write test**

Create `frontend/tests/stockDisplayModel.test.ts`:

```ts
import assert from "node:assert/strict";
import { normalizeStockRows, parseNumberOrZero } from "../src/components/screener/stockDisplayModel";

const rows = normalizeStockRows([
  {
    ticker: "FPT",
    name: "FPT Corp",
    exchange: "HOSE",
    sector_name: "Technology",
    market_cap: "120500000000000",
    pe_ratio: "20.5",
    pb_ratio: "4.1",
    roe: "25",
    roa: "10",
    change_1d: 2.34,
    change_1w: null,
    change_1m: null,
    change_6m: null,
    change_1y: null,
    change_3y: null,
    free_float: null,
    free_float_shares: null,
    volume: 1000000,
    avg_volume_30d: 900000,
    trade_value: 50000000000,
    deal_value: null,
    turnover_rate: 1.2,
    free_float_turnover_rate: 2.3,
    amplitude: 3.4,
    change_5d: 5.6,
    sector_code: null,
  },
]);

assert.equal(parseNumberOrZero("12.5"), 12.5);
assert.equal(parseNumberOrZero(null), 0);
assert.equal(rows.length, 1);
assert.equal(rows[0].ticker, "FPT");
assert.equal(rows[0].companyName, "FPT Corp");
assert.equal(rows[0].exchange, "HOSE");
assert.equal(rows[0].sectorName, "Technology");
assert.equal(rows[0].marketCap, 120500000000000);
assert.equal(rows[0].change1d, 2.34);
assert.equal(rows[0].change5d, 5.6);

console.log("stockDisplayModel tests passed");
```

- [ ] **Step 2: Run and see failure**

```bash
cd frontend && npx tsx tests/stockDisplayModel.test.ts
```

Expected: fails because `stockDisplayModel.ts` does not exist.

- [ ] **Step 3: Implement model**

Create `frontend/src/components/screener/stockDisplayModel.ts`:

```ts
import type { Stock } from "../../types/stock";

export interface StockDisplayRow {
  ticker: string;
  companyName: string;
  exchange: string;
  sectorName: string;
  marketCap: number;
  pe: number;
  pb: number;
  roe: number;
  roa: number;
  change1d: number | null;
  change5d: number | null;
  volume: number;
  tradeValue: number;
  dealValue: number;
  turnoverRate: number | null;
  freeFloatTurnoverRate: number | null;
  amplitude: number | null;
  lastUpdated: string | null;
  raw: Stock;
}

export function parseNumberOrZero(value: string | number | null | undefined): number {
  if (value === null || value === undefined || value === "") return 0;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function normalizeStockRows(rows: Stock[]): StockDisplayRow[] {
  return rows.map((row) => ({
    ticker: row.ticker,
    companyName: row.name,
    exchange: row.exchange,
    sectorName: row.sector_name ?? "",
    marketCap: parseNumberOrZero(row.market_cap),
    pe: parseNumberOrZero(row.pe_ratio),
    pb: parseNumberOrZero(row.pb_ratio),
    roe: parseNumberOrZero(row.roe),
    roa: parseNumberOrZero(row.roa),
    change1d: row.change_1d,
    change5d: row.change_5d ?? null,
    volume: row.volume ?? 0,
    tradeValue: row.trade_value ?? 0,
    dealValue: row.deal_value ?? 0,
    turnoverRate: row.turnover_rate ?? null,
    freeFloatTurnoverRate: row.free_float_turnover_rate ?? null,
    amplitude: row.amplitude ?? null,
    lastUpdated: null,
    raw: row,
  }));
}
```

- [ ] **Step 4: Run test and pass**

```bash
cd frontend && npx tsx tests/stockDisplayModel.test.ts
```

Expected: `stockDisplayModel tests passed`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/screener/stockDisplayModel.ts frontend/tests/stockDisplayModel.test.ts
git commit -m "test: cover stock display model"
```

### Task 2.2: Extract Shared Stock Dataset Hook

**Files:**
- Create: `frontend/src/components/screener/useStockDataset.ts`
- Modify: `frontend/src/components/screener/StockTable.tsx`
- Create: `frontend/src/components/screener/StockDesktopTable.tsx`

- [ ] **Step 1: Create hook shell**

Create `useStockDataset.ts` using `useStocks`, `useFilterStore`, `useWatchlistStore`, and `normalizeStockRows`. It must expose:

```ts
export interface StockDatasetModel {
  rows: StockDisplayRow[];
  allRows: StockDisplayRow[];
  isLoading: boolean;
  isError: boolean;
  errorMessage: string | null;
  ordering: string;
  setOrdering: (ordering: string) => void;
  sortColumn: string | null;
  sortDirection: "asc" | "desc" | null;
  latestUpdateTime: string;
  resultCount: number;
  totalCount: number;
}
```

- [ ] **Step 2: Move desktop table render**

Move current desktop render from `StockTable.tsx` into `StockDesktopTable.tsx`. Keep public `StockTable` props unchanged and have `StockTable` call `useStockDataset`, then render `StockDesktopTable`.

- [ ] **Step 3: Preserve CSV and context menu behavior**

Keep existing `StockTableRef.exportToCsv` behavior by forwarding the ref from `StockTable` and passing dataset rows to the CSV implementation.

- [ ] **Step 4: Verify desktop**

Run:

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:desktop
```

Expected: desktop Market and Screener screenshots remain visually equivalent.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/screener/useStockDataset.ts frontend/src/components/screener/StockDesktopTable.tsx frontend/src/components/screener/StockTable.tsx
git commit -m "refactor: extract shared stock dataset"
```

### Task 2.3: Add Market View Query Handling

**Files:**
- Modify: `frontend/src/pages/MarketPage.tsx`
- Modify: `frontend/src/components/layout/MobileBottomTabs.tsx`

- [ ] **Step 1: Read query state**

In `MarketPage.tsx`, use React Router search params:

```ts
const [searchParams, setSearchParams] = useSearchParams();
const explicitView = getMarketViewFromSearch(`?${searchParams.toString()}`);
```

- [ ] **Step 2: Resolve default mobile view**

Use:

```ts
const resolvedView = explicitView ?? (isMobile && isAuthenticated && isWatchlistLoaded && watchlistSize > 0 ? "watchlist" : "market");
```

Use existing `useAuthStore` and `useWatchlistStore`.

- [ ] **Step 3: Add tab controls**

Mobile Market tabs:

```text
Watchlist | HOSE | HNX | UPCOM
```

`Watchlist` sets `view=watchlist`. Exchange tabs set `view=market` and selected exchange.

- [ ] **Step 4: Desktop preservation**

Desktop `/market` must keep the current default behavior. Do not force `view` query on desktop.

- [ ] **Step 5: Verify**

Run:

```bash
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: both commands exit 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/pages/MarketPage.tsx frontend/src/components/layout/MobileBottomTabs.tsx
git commit -m "feat: add mobile market view routing"
```

### Task 2.4: Add Stock Mobile List

**Files:**
- Create: `frontend/src/components/screener/StockMobileRow.tsx`
- Create: `frontend/src/components/screener/StockMobileList.tsx`
- Create: `frontend/src/components/screener/MobileSortSheet.tsx`
- Modify: `frontend/src/pages/MarketPage.tsx`

- [ ] **Step 1: Create row component**

`StockMobileRow` props:

```ts
interface StockMobileRowProps {
  row: StockDisplayRow;
  onNavigate: (ticker: string) => void;
}
```

Layout:

```text
height: 64px
primary: ticker, companyName, change1d
secondary: exchange, sectorName, marketCap
star button: 44x44 target
```

The star button must call `event.stopPropagation()`.

- [ ] **Step 2: Create virtualized list**

Use `react-window` `List` with:

```tsx
rowHeight={64}
rowCount={rows.length}
overscanCount={8}
```

- [ ] **Step 3: Add sort sheet**

`MobileSortSheet` lists sortable fields:

```ts
[
  { label: "Ticker", ordering: "ticker" },
  { label: "1D", ordering: "change_1d" },
  { label: "5D", ordering: "change_5d" },
  { label: "Market Cap", ordering: "market_cap" },
  { label: "Turnover", ordering: "turnover_rate" },
]
```

Use shared `setOrdering`.

- [ ] **Step 4: Wire into Market mobile**

In `MarketPage.tsx`, render:

```tsx
{isMobile ? (
  <StockMobileList
    rows={stockModel.rows}
    isLoading={stockModel.isLoading}
    isError={stockModel.isError}
    errorMessage={stockModel.errorMessage}
    onSortChange={stockModel.setOrdering}
  />
) : (
  <StockTable
    visibleColumns={columns}
    density="compact"
    activeFilters={activeFilters}
    queryParams={queryParams}
    useStoreFilters={false}
    sectorDisplayLevel={sectorDisplayLevel}
  />
)}
```

Desktop branch must remain unchanged.

- [ ] **Step 5: Verify**

Run:

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: commands exit 0; mobile Market no longer requires horizontal scroll for common fields.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/screener/StockMobileRow.tsx frontend/src/components/screener/StockMobileList.tsx frontend/src/components/screener/MobileSortSheet.tsx frontend/src/pages/MarketPage.tsx
git commit -m "feat: add mobile market stock list"
```

### Phase 2 Verification Gate

- [ ] Run global verification commands.
- [ ] Confirm `frontend/tests/smoke-desktop-critical.spec.ts` includes a Market desktop check for header visibility, desktop table/list container visibility, and absence of the mobile stock list at 1440px.
- [ ] Run `cd frontend && npm run bundle:compare`.
- [ ] Confirm bundle delta is under 15KB gzip or document the exact changed chunks and reason.
- [ ] Commit phase:

```bash
git commit --allow-empty -m "chore: complete mobile market phase"
```

---

## Phase 3: Screener Mobile Filters

### Task 3.1: Add Mobile Filter Model Tests

**Files:**
- Create: `frontend/tests/mobileFilterModel.test.ts`
- Modify or create: `frontend/src/components/screener/mobileFilterModel.ts`

- [ ] **Step 1: Write test**

Create `frontend/tests/mobileFilterModel.test.ts`:

```ts
import assert from "node:assert/strict";
import { countMobileFilterSections, getMobileFilterSections } from "../src/components/screener/mobileFilterModel";

const sections = getMobileFilterSections();
assert.deepEqual(sections.map((section) => section.id), ["general", "technical", "ratios"]);
assert.equal(countMobileFilterSections(sections), 3);
assert.ok(sections.every((section) => section.label.length > 0));
assert.ok(sections.every((section) => section.filters.length > 0));

console.log("mobileFilterModel tests passed");
```

- [ ] **Step 2: Run and see failure**

```bash
cd frontend && npx tsx tests/mobileFilterModel.test.ts
```

Expected: fails because model file does not exist.

- [ ] **Step 3: Implement model**

Create `frontend/src/components/screener/mobileFilterModel.ts`:

```ts
export interface MobileFilterSection {
  id: "general" | "technical" | "ratios";
  label: string;
  filters: string[];
}

export function getMobileFilterSections(): MobileFilterSection[] {
  return [
    { id: "general", label: "General", filters: ["exchange", "icb", "marketCap", "volume"] },
    { id: "technical", label: "Technical", filters: ["priceChange", "ma", "macd", "bollinger"] },
    { id: "ratios", label: "Ratios", filters: ["pe", "pb", "roe", "roa"] },
  ];
}

export function countMobileFilterSections(sections: MobileFilterSection[]): number {
  return sections.length;
}
```

- [ ] **Step 4: Run and pass**

```bash
cd frontend && npx tsx tests/mobileFilterModel.test.ts
```

Expected: `mobileFilterModel tests passed`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/screener/mobileFilterModel.ts frontend/tests/mobileFilterModel.test.ts
git commit -m "test: cover mobile filter model"
```

### Task 3.2: Add Mobile Filter Sheet

**Files:**
- Create: `frontend/src/components/screener/MobileFilterSheet.tsx`
- Modify: `frontend/src/pages/Screener.tsx`

- [ ] **Step 1: Create sheet**

Create `MobileFilterSheet` with props:

```ts
interface MobileFilterSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}
```

Use `MobileSheet`, `getMobileFilterSections`, and `useFilterStore`.

- [ ] **Step 2: Add actions**

Sticky footer buttons:

```text
Apply | Clear | Close
```

`Apply` writes draft values to `filterStore`. `Clear` calls the same reset path as desktop. `Close` closes the sheet without applying draft changes.

- [ ] **Step 3: Wire trigger in Screener**

In `Screener.tsx`, show a mobile-only filter trigger:

```tsx
<button className="mobile-touch-target md:hidden" aria-label="Open filters">
```

Show active count badge from `filterStore.getActiveFilterCount()`.

- [ ] **Step 4: Verify**

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:mobile
```

Expected: exits 0; `/screener` mobile screenshot has no horizontal overflow.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/screener/MobileFilterSheet.tsx frontend/src/pages/Screener.tsx
git commit -m "feat: add mobile screener filter sheet"
```

### Task 3.3: Add Mobile ICB Drilldown

**Files:**
- Create: `frontend/src/components/screener/MobileICBDrilldown.tsx`
- Modify: `frontend/src/components/screener/MobileFilterSheet.tsx`
- Modify: `frontend/src/components/screener/ICBFilterDropdown.tsx` only to extract shared fetch helpers if needed.

- [ ] **Step 1: Create drilldown component**

Props:

```ts
interface MobileICBDrilldownProps {
  value: {
    icb_level1?: string;
    icb_level2?: string;
    icb_level3?: string;
    icb_level4?: string;
  };
  onChange: (value: MobileICBDrilldownProps["value"]) => void;
}
```

- [ ] **Step 2: Implement levels**

Use full-width 48px rows for each level. Breadcrumb:

```text
Level 1 / Level 2 / Level 3 / Level 4
```

Back button:

```tsx
aria-label="Back to previous ICB level"
```

- [ ] **Step 3: Wire into filter sheet**

The ICB filter row opens or expands `MobileICBDrilldown`. Clear resets all ICB levels.

- [ ] **Step 4: Verify**

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:mobile
```

Expected: exits 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/screener/MobileICBDrilldown.tsx frontend/src/components/screener/MobileFilterSheet.tsx frontend/src/components/screener/ICBFilterDropdown.tsx
git commit -m "feat: add mobile ICB drilldown"
```

### Task 3.4: Reuse Stock Mobile List In Screener

**Files:**
- Modify: `frontend/src/pages/Screener.tsx`
- Modify: `frontend/src/components/screener/useStockDataset.ts` if it needs a Screener mode.

- [ ] **Step 1: Branch results presentation**

In `Screener.tsx`:

```tsx
{isMobile ? (
  <StockMobileList
    rows={stockModel.rows}
    isLoading={stockModel.isLoading}
    isError={stockModel.isError}
    errorMessage={stockModel.errorMessage}
    onSortChange={stockModel.setOrdering}
  />
) : (
  <StockTable
    ref={tableRef}
    visibleColumns={columns}
    density="compact"
    activeFilters={activeFilters}
  />
)}
```

Use the same shared dataset model and filter store.

- [ ] **Step 2: Preserve desktop**

Desktop `FilterWorkbench` remains visible and unchanged for `md` and above.

- [ ] **Step 3: Verify**

```bash
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: desktop Screener screenshot remains equivalent; mobile Screener uses list layout.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/Screener.tsx frontend/src/components/screener/useStockDataset.ts
git commit -m "feat: reuse mobile stock list in screener"
```

### Phase 3 Verification Gate

- [ ] Run global verification commands.
- [ ] Confirm `frontend/tests/smoke-desktop-critical.spec.ts` includes a Screener desktop check for `FilterWorkbench` visibility and absence of the mobile filter trigger at 1440px.
- [ ] Run `cd frontend && npm run bundle:compare`.
- [ ] Device check on iOS Safari or Android Chrome if available.
- [ ] Commit phase:

```bash
git commit --allow-empty -m "chore: complete mobile screener phase"
```

---

## Phase 4: Company Detail And Chart Mobile Workflow

### Task 4.1: Extract Company Tab Model

**Files:**
- Create: `frontend/src/pages/company/companyTabsModel.ts`
- Create: `frontend/tests/companyTabs.test.ts`

- [ ] **Step 1: Write test**

Create `frontend/tests/companyTabs.test.ts`:

```ts
import assert from "node:assert/strict";
import { COMPANY_TABS, getCompanyTabById } from "../src/pages/company/companyTabsModel";

assert.deepEqual(
  COMPANY_TABS.map((tab) => tab.id),
  ["chart", "fundamentals", "financials", "health", "profile", "dividends", "events"],
);

assert.equal(getCompanyTabById("chart")?.label, "Chart");
assert.equal(getCompanyTabById("unknown"), undefined);

console.log("companyTabs tests passed");
```

- [ ] **Step 2: Run and see failure**

```bash
cd frontend && npx tsx tests/companyTabs.test.ts
```

Expected: fails because model file does not exist.

- [ ] **Step 3: Implement model**

Create `frontend/src/pages/company/companyTabsModel.ts`:

```ts
export type CompanyTabId =
  | "chart"
  | "fundamentals"
  | "financials"
  | "health"
  | "profile"
  | "dividends"
  | "events";

export interface CompanyTabDefinition {
  id: CompanyTabId;
  label: string;
}

export const COMPANY_TABS: CompanyTabDefinition[] = [
  { id: "chart", label: "Chart" },
  { id: "fundamentals", label: "Fundamentals" },
  { id: "financials", label: "Financials" },
  { id: "health", label: "Health" },
  { id: "profile", label: "Profile" },
  { id: "dividends", label: "Dividends" },
  { id: "events", label: "Events" },
];

export function getCompanyTabById(id: string): CompanyTabDefinition | undefined {
  return COMPANY_TABS.find((tab) => tab.id === id);
}
```

- [ ] **Step 4: Run and pass**

```bash
cd frontend && npx tsx tests/companyTabs.test.ts
```

Expected: `companyTabs tests passed`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/company/companyTabsModel.ts frontend/tests/companyTabs.test.ts
git commit -m "test: cover company tab model"
```

### Task 4.2: Phase 4a State Extraction

**Files:**
- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Create: `frontend/src/pages/company/useCompanyData.ts`
- Create: `frontend/src/pages/company/useCompanyChartState.ts`
- Create: `frontend/src/pages/company/useCompanyTabs.ts`

- [ ] **Step 1: Extract company data hook**

Move company info fetch/loading/error state into:

```ts
export function useCompanyData(ticker: string | undefined) {
  // returns company, loading, error, refetch-compatible state
}
```

Use the same endpoints currently used in `CompanyDetail.tsx`.

- [ ] **Step 2: Extract chart state hook**

Move timeframe, price mode, indicator configs, and drawing state into:

```ts
export function useCompanyChartState() {
  // returns chart state and setters currently owned by CompanyDetail
}
```

- [ ] **Step 3: Extract tab hook**

Use `COMPANY_TABS`:

```ts
export function useCompanyTabs(initialTab: CompanyTabId = "chart") {
  const [activeTab, setActiveTab] = useState<CompanyTabId>(initialTab);
  return { tabs: COMPANY_TABS, activeTab, setActiveTab };
}
```

- [ ] **Step 4: Remove direct viewport checks from CompanyDetail**

Replace direct `window.innerWidth` render checks with `useViewportMode`.

- [ ] **Step 5: Verify line count**

Run:

```bash
(Get-Content -LiteralPath frontend/src/pages/CompanyDetail.tsx).Count
```

Expected: below 1200 lines after Phase 4a.

- [ ] **Step 6: Verify desktop**

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:desktop
```

Expected: desktop Company route renders and screenshot is visually equivalent.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/pages/CompanyDetail.tsx frontend/src/pages/company/useCompanyData.ts frontend/src/pages/company/useCompanyChartState.ts frontend/src/pages/company/useCompanyTabs.ts
git commit -m "refactor: extract company detail state"
```

### Task 4.3: Phase 4b Mobile Chart Controls

**Files:**
- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Modify: `frontend/src/components/company/CandleVolumeChart.tsx`
- Create: `frontend/src/components/company/chart/MobileChartToolbar.tsx`
- Create: `frontend/src/components/company/chart/MobileIndicatorSheet.tsx`
- Create: `frontend/src/components/company/chart/MobileDrawingSheet.tsx`
- Create: `frontend/src/components/company/chart/MobileChartSidebarDrawer.tsx`

- [ ] **Step 1: Create mobile toolbar**

`MobileChartToolbar` props:

```ts
interface MobileChartToolbarProps {
  timeframe: string;
  onTimeframeChange: (timeframe: string) => void;
  priceMode: string;
  onPriceModeChange: (mode: string) => void;
  onOpenIndicators: () => void;
  onOpenDrawingTools: () => void;
}
```

Timeframe buttons:

```ts
["1D", "1W", "1M", "3M", "1Y", "All"]
```

- [ ] **Step 2: Create indicator sheet**

Use `MobileSheet` with title `Indicators`. Render existing indicator configs as 44px toggle rows.

- [ ] **Step 3: Create drawing sheet**

Use `MobileSheet` with title `Draw`. Render drawing tool groups as touch-friendly grid buttons.

- [ ] **Step 4: Update chart height**

In `CompanyDetail.tsx` and `CandleVolumeChart.tsx`, compute mobile chart height from container/viewport mode, not inline `window.innerWidth` checks.

- [ ] **Step 5: Touch crosshair**

Implement long-press crosshair using lightweight-charts APIs if available. If unreliable, implement tap-to-inspect fallback and add an `aria-live` value announcement.

- [ ] **Step 6: Verify**

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: all exit 0. Mobile `/stocks/FPT` screenshot shows touch controls; desktop chart toolbar remains equivalent.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/pages/CompanyDetail.tsx frontend/src/components/company/CandleVolumeChart.tsx frontend/src/components/company/chart/MobileChartToolbar.tsx frontend/src/components/company/chart/MobileIndicatorSheet.tsx frontend/src/components/company/chart/MobileDrawingSheet.tsx frontend/src/components/company/chart/MobileChartSidebarDrawer.tsx
git commit -m "feat: add mobile chart controls"
```

### Task 4.4: Phase 4c Company Section Split

**Files:**
- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Create: section files under `frontend/src/pages/company/`

- [ ] **Step 1: Create section files**

Create:

```text
frontend/src/pages/company/CompanyHeader.tsx
frontend/src/pages/company/CompanyTabBar.tsx
frontend/src/pages/company/CompanyChartSection.tsx
frontend/src/pages/company/CompanyFundamentalSection.tsx
frontend/src/pages/company/CompanyFinancialsSection.tsx
frontend/src/pages/company/CompanyHealthSection.tsx
frontend/src/pages/company/CompanyProfileSection.tsx
frontend/src/pages/company/CompanyDividendsSection.tsx
frontend/src/pages/company/CompanyEventsSection.tsx
```

- [ ] **Step 2: Move JSX incrementally**

Move one visual section per edit. After each move:

```bash
cd frontend && npm run build
```

Expected: exits 0 after every section move.

- [ ] **Step 3: Add mobile tab bar**

`CompanyTabBar` uses:

```tsx
role="tablist"
role="tab"
aria-selected={active}
```

Mobile uses horizontal scroll. Desktop uses existing standard tab layout.

- [ ] **Step 4: Verify line count**

Run:

```bash
(Get-Content -LiteralPath frontend/src/pages/CompanyDetail.tsx).Count
```

Expected: below 400 lines.

- [ ] **Step 5: Verify desktop and mobile**

```bash
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: all exit 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/pages/CompanyDetail.tsx frontend/src/pages/company
git commit -m "refactor: split company detail sections"
```

### Phase 4 Verification Gate

- [ ] Run global verification commands.
- [ ] Confirm `frontend/tests/smoke-desktop-critical.spec.ts` includes Company desktop checks for tab bar visibility, chart toolbar visibility, and absence of mobile chart sheet triggers at 1440px.
- [ ] Run `cd frontend && npm run bundle:compare`.
- [ ] Confirm `CompanyDetail.tsx` is below 400 lines.
- [ ] Confirm no direct `window.innerWidth` remains in `frontend/src/pages/CompanyDetail.tsx`.
- [ ] Commit phase:

```bash
git commit --allow-empty -m "chore: complete mobile company phase"
```

---

## Phase 5: Statistics And Snapshot Mobile Patterns

### Task 5.1: Add Shared Mobile Statistics Tabs

**Files:**
- Create: `frontend/src/components/statistics/MobileStatisticsTabs.tsx`
- Modify: `frontend/src/pages/StatisticsPage.tsx`

- [ ] **Step 1: Create mobile tabs**

Props:

```ts
interface MobileStatisticsTabsProps {
  tabs: Array<{ id: string; label: string }>;
  activeTab: string;
  onChange: (id: string) => void;
}
```

Render horizontal pill tabs with:

```tsx
role="tablist"
role="tab"
aria-selected={tab.id === activeTab}
```

- [ ] **Step 2: Wire StatisticsPage**

Use mobile tabs below 768px. Preserve existing desktop tab selector.

- [ ] **Step 3: Verify**

```bash
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected: desktop unchanged; mobile tabs fit 360px without cramped labels.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/statistics/MobileStatisticsTabs.tsx frontend/src/pages/StatisticsPage.tsx
git commit -m "feat: add mobile statistics tabs"
```

### Task 5.2: Add Mobile Ranking List Pattern

**Files:**
- Create: `frontend/src/components/statistics/MobileRankingList.tsx`
- Modify: statistics tab components that show ranking tables.

- [ ] **Step 1: Create list component**

Props:

```ts
interface MobileRankingListProps {
  rows: Array<{
    id: string;
    title: string;
    subtitle?: string;
    primaryMetric: string;
    secondaryMetric?: string;
    tone?: "positive" | "negative" | "neutral";
  }>;
}
```

Use semantic list markup:

```tsx
<ul role="list">
  {rows.map((row) => (
    <li key={row.id} role="listitem" className="border-b border-[#2a2a2a] px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-mobile-label font-semibold">{row.title}</p>
          {row.subtitle ? <p className="truncate text-mobile-data-secondary text-[#a8a8a8]">{row.subtitle}</p> : null}
        </div>
        <div className="text-right text-mobile-data-primary">{row.primaryMetric}</div>
      </div>
    </li>
  ))}
</ul>
```

- [ ] **Step 2: Convert common ranking views**

Use `MobileRankingList` in at least two tabs before keeping it as shared. Good first targets:

```text
frontend/src/components/statistics/FactorICTab.tsx
frontend/src/components/statistics/MoneyFlowTab.tsx
```

- [ ] **Step 3: Add non-color fallback**

Every positive/negative metric must include text or icon direction, not only color.

- [ ] **Step 4: Verify**

```bash
cd frontend && npm run build
cd frontend && npm run test:smoke:mobile
```

Expected: exits 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/statistics/MobileRankingList.tsx frontend/src/components/statistics/FactorICTab.tsx frontend/src/components/statistics/MoneyFlowTab.tsx
git commit -m "feat: add mobile statistics ranking lists"
```

### Task 5.3: Replace Hover Tooltips With Tap Detail On Mobile

**Files:**
- Modify: `frontend/src/components/statistics/FootprintTab.tsx`
- Modify: `frontend/src/components/statistics/MoneyFlowTab.tsx`
- Modify: `frontend/src/components/statistics/MicrostructureTab.tsx`

- [ ] **Step 1: Identify hover-only details**

Search:

```bash
rg -n "hover|tooltip|window.innerWidth" frontend/src/components/statistics
```

Record touched components in the phase note.

- [ ] **Step 2: Add tap detail state**

For mobile, use a selected row/point state:

```ts
const [expandedId, setExpandedId] = useState<string | null>(null);
```

Render details inline or in `MobileSheet`.

- [ ] **Step 3: Add aria-expanded**

Every tap detail trigger uses:

```tsx
aria-expanded={expandedId === rowId}
```

- [ ] **Step 4: Verify**

```bash
cd frontend && npm run test:smoke:mobile
```

Expected: exits 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/statistics/FootprintTab.tsx frontend/src/components/statistics/MoneyFlowTab.tsx frontend/src/components/statistics/MicrostructureTab.tsx
git commit -m "feat: add mobile tap details for statistics"
```

### Task 5.4: Snapshot Mobile Overflow Pass

**Files:**
- Modify: `frontend/src/pages/BigSnapshotPage.tsx`
- Modify: `frontend/src/components/snapshot/*` where smoke screenshots show mobile overflow.

- [ ] **Step 1: Run mobile screenshot**

```bash
cd frontend && npm run test:smoke:mobile
```

Open `frontend/output/playwright/mobile/_statistics.png` and add a temporary smoke route for `/snapshot` if it is not already covered.

- [ ] **Step 2: Fix primary overflow**

For snapshot components that overflow at 360px:

- Prefer wrapping labels.
- Use compact summary rows before horizontal scroll.
- Keep desktop tables unchanged.

- [ ] **Step 3: Verify no horizontal overflow**

Run:

```bash
cd frontend && npm run test:smoke:mobile
```

Expected: Playwright overflow assertion passes.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/BigSnapshotPage.tsx frontend/src/components/snapshot
git commit -m "fix: improve snapshot mobile layouts"
```

### Phase 5 Verification Gate

- [ ] Run global verification commands.
- [ ] Confirm `frontend/tests/smoke-desktop-critical.spec.ts` includes Statistics and Snapshot desktop checks for desktop tab/table visibility and absence of mobile-only tab/list controls at 1440px.
- [ ] Run `cd frontend && npm run bundle:compare`.
- [ ] Confirm statistics and snapshot desktop screenshots remain equivalent.
- [ ] Commit phase:

```bash
git commit --allow-empty -m "chore: complete mobile statistics phase"
```

---

## Final Acceptance Checklist

- [ ] Phase 0 verification passed.
- [ ] Phase 1 verification passed.
- [ ] Phase 2 verification passed.
- [ ] Phase 3 verification passed.
- [ ] Phase 4 verification passed.
- [ ] Phase 5 verification passed.
- [ ] `frontend/src/components/ui/ui/use-mobile.ts` is deleted.
- [ ] `frontend/src/pages/CompanyDetail.tsx` is below 400 lines.
- [ ] `rg -n "window\\.innerWidth" frontend/src/pages/CompanyDetail.tsx` returns no matches.
- [ ] Mobile bottom nav has exactly 4 visible tabs.
- [ ] `/market?view=watchlist` and `/market?view=market` both render correctly on mobile.
- [ ] Desktop screenshots have no unintended visual regressions.
- [ ] All bottom sheets use `MobileSheet` or the shared Drawer primitive.
- [ ] Bundle delta is within phase budgets or documented with changed chunks.
- [ ] Post-launch items remain unimplemented: pull-to-refresh, stock-row swipe actions, optional mobile table mode.

## Final Verification Commands

Run:

```bash
cd frontend && npm run build
cd frontend && npm test
cd frontend && npm run lint
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:desktop:critical
cd frontend && npm run test:smoke:mobile
cd frontend && npm run bundle:compare
```

Expected: all commands exit 0. Bundle comparison output is included in the final phase note.
