# Mobile UI Refactor Design - 2026-07-03 (Revised)

## Decision Summary

We will refactor the mobile UI by improving shared architecture, not by adding isolated mobile patches. The project accepts deeper shared-component refactors when they make the codebase cleaner, but every phase must prove that desktop behavior did not regress.

The refactor will use this principle:

> Shared data/model logic, split presentation where mobile and desktop workflows differ.

Desktop remains the reference experience. Mobile gets purpose-built presentation for dense workflows such as market tables, screener filters, chart tools, and statistics rankings.

## Implementation Readiness Status

This document is the source-of-truth architecture spec for the mobile UI refactor. It is now ready to be converted into phase-by-phase implementation plans.

Execution rules:

- Do not implement all phases from this document in one pass.
- Create one implementation plan per phase under `docs/superpowers/plans/`.
- Phase 0 must be completed and verified before Phase 1 begins.
- Each later phase must preserve the desktop regression gate from this spec.
- If implementation reveals a contradiction, update this spec first, then update the active phase plan.

Recommended first implementation plan:

- `docs/superpowers/plans/2026-07-03-mobile-ui-refactor-phase-0-foundations.md`

## Target Users And Mobile Context

### Primary Persona: Active Retail Investor (Vietnam Market)

- Checks watchlist and market prices multiple times per day on phone.
- Uses desktop for deep analysis, charting, and screener sessions.
- Uses mobile for quick price checks, watchlist monitoring, and reading company summaries while away from desk.
- Connection: Vietnam 4G (30 Mbps typical, 3G in some areas).
- Devices: iPhone SE through iPhone 16 Pro Max, mid-range Android (Samsung A-series, Xiaomi).

### Top 3 Mobile Use Cases

1. **Quick price check**: Open app, see watchlist prices and daily change in under 2 seconds.
2. **Ticker lookup**: Search a ticker, see price chart and key fundamentals.
3. **Market scan**: Browse Market or Screener to spot movers, apply basic filters.

### Top 3 Pain Points (Current State)

1. Bottom nav shows 8 tabs that overflow and are too small to tap.
2. Tables require horizontal scroll for basic fields on phone screens.
3. Chart controls and drawing tools are hover-only, unusable on touch.

## Goals

- Improve mobile usability without degrading the current desktop UI.
- Reduce duplicated table/filter/chart logic before adding new mobile components.
- Make mobile navigation, search, filters, stock lists, and chart controls touch-native.
- Fix foundational mobile issues early: safe-area, viewport height, breakpoint policy, mojibake, hover-only menus.
- Establish QA gates that catch desktop regressions after each phase.
- Meet minimum accessibility standards for touch devices.
- Keep JavaScript bundle under a defined performance budget.

## Non-Goals

- Redesigning the desktop visual language.
- Replacing all tables with cards on desktop.
- Rewriting the data API layer.
- Solving every Statistics tab in the first implementation phase.
- Creating pixel-perfect final mobile layouts before device testing.
- Offline-first or PWA capabilities (future consideration).

## Locked Decisions For Implementation

These decisions are no longer open during the first implementation pass.

### Watchlist Versus Market Routing

Mobile bottom navigation must distinguish Watchlist and Market with query parameters:

- Watchlist tab: `/market?view=watchlist`.
- Market tab: `/market?view=market`.
- Bare `/market` on mobile resolves to `watchlist` only when the user is authenticated, watchlist data has loaded, and at least one ticker exists. Otherwise it resolves to `market`.
- Bare `/market` on desktop preserves the current desktop Market behavior.
- Active bottom-tab state reads both `location.pathname` and `location.search`.

The Market page owns this view state. It must keep the URL in sync when users switch between `Watchlist | HOSE | HNX | UPCOM`.

### Search Behavior

`MobileSearchOverlay` must support two explicit modes:

- `mode="navigate"`: used by the mobile header. Submitting a ticker navigates to `/stocks/{ticker}`.
- `mode="filter"`: used by Market and Screener list surfaces. Submitting or typing filters the current list through shared filter/search state.

Phase 1 implements `mode="navigate"`. Phase 2 wires `mode="filter"` into Market and Screener list workflows.

### Deferred Gestures

Swipe-to-action on stock rows and pull-to-refresh are deferred until after the first mobile refactor release. Phase 1 may leave extension points, but neither gesture is part of Phase 1 or Phase 2 acceptance criteria.

### Bottom Sheet Primitive

Use the existing `frontend/src/components/ui/ui/drawer.tsx` wrapper around `vaul` as the base primitive for all mobile bottom sheets. Do not create an unrelated custom sheet implementation.

Phase 0 must adapt this primitive or add a focused `MobileSheet` wrapper so all sheets share:

- 50% and 85% snap targets where the flow needs snapping.
- 4px by 36px visible drag handle.
- Safe-area bottom padding.
- Focus trap and Escape-to-close behavior.
- `prefers-reduced-motion` support.

### Existing Repo Baseline

The implementation must account for the current frontend state:

- `frontend/package.json` currently has `dev`, `build`, `test`, `lint`, and `preview` scripts, but no Playwright scripts.
- Existing tests are plain `tsx`/Node assert tests under `frontend/tests/`; `npm test` currently runs only a subset.
- `react-window` is already installed and used by `StockTable`.
- `vaul`, Radix Dialog, Radix Popover, and `cmdk` are already installed.
- `frontend/src/lib/hooks/useIsMobile.ts` and `frontend/src/components/ui/ui/use-mobile.ts` both exist; the latter is the duplicate to remove.

## Core Architecture

### 1. Responsive Policy

Use CSS-first responsive behavior by default.

CSS should handle:

- Visibility and stacking: `md:hidden`, `hidden md:block`, `max-md:*`.
- Spacing, padding, safe-area, and sheet sizing.
- Simple layout changes where the component tree remains the same.

JavaScript viewport hooks should handle:

- Component tree changes where the workflow differs, such as desktop table versus mobile list.
- Touch-only alternatives for hover/flyout UI.
- Chart layout changes that require different measured dimensions.

Do not use ad hoc `window.innerWidth` checks in render paths. Route viewport-dependent logic through the shared viewport hook.

### 2. Breakpoint And Input Contract

Define one shared breakpoint policy with input-mode awareness:

- Mobile: `< 768px`.
- Desktop/tablet layout baseline: `>= 768px`.
- Optional small-phone refinements: `< 390px`, only for chart height or very cramped controls.

Supplement width breakpoints with input detection:

- `@media (pointer: coarse)` to detect touch-primary devices.
- `@media (hover: none)` to hide hover-only affordances.
- This means iPad (768px+, touch) can receive desktop layout but with touch-friendly controls.

The existing `frontend/src/lib/hooks/useIsMobile.ts` is the canonical width hook. Phase 0 must either extend it or add `frontend/src/lib/hooks/useViewportMode.ts` for input-mode awareness. Keep `useIsMobile()` as a stable export for existing consumers, but route new code through the richer viewport contract when touch or hover capability matters.

Required viewport contract:

```ts
interface ViewportMode {
  isMobile: boolean;      // max-width: 767px
  isSmallPhone: boolean;  // max-width: 389px
  isTouch: boolean;       // pointer: coarse
  canHover: boolean;      // hover: hover
}
```

The duplicate at `frontend/src/components/ui/ui/use-mobile.ts` must be removed and all consumers migrated. Components must not invent local breakpoints.

Orientation: landscape phone layouts are not explicitly targeted but must not break. Horizontal scroll and overflow must degrade gracefully.

### 3. Shared Model, Split Presentation

For complex components, split responsibilities into model and view:

```text
shared hook/model
  fetch
  normalize
  filter
  sort
  selection/count
  loading/error

desktop presentation
  dense table
  sticky columns
  horizontal scroll
  hover affordances

mobile presentation
  list/card rows
  touch actions
  bottom sheets
  tap-to-detail
```

This prevents duplicate bug fixes across desktop and mobile.

### 4. Mobile Design Tokens

These tokens apply to all mobile components and must be defined in Phase 0.

#### Touch Targets

- Minimum interactive target: 44x44px (consistent with Apple HIG).
- Recommended target for primary actions: 48x48px.
- Spacing between adjacent targets: minimum 8px.

#### Bottom Sheets

- Snap positions: 50% viewport height (half), 85% viewport height (expanded), swipe-to-dismiss.
- Always include a visible drag handle (4px x 36px, rounded, centered).
- Backdrop: `rgba(0, 0, 0, 0.5)` with 200ms fade transition.
- Sheet content must trap focus when open.
- Implementation primitive: existing `frontend/src/components/ui/ui/drawer.tsx` / `vaul`, wrapped or extended once in Phase 0.

#### Typography Scale (Mobile)

| Token | Family | Size | Weight | Line Height | Usage |
|-------|--------|------|--------|-------------|-------|
| `mobile-data-primary` | JetBrains Mono | 13px | 500 | 18px | Prices, numbers |
| `mobile-data-secondary` | JetBrains Mono | 11px | 400 | 14px | Volume, secondary metrics |
| `mobile-label` | Inter | 14px | 400 | 20px | Row labels, body text |
| `mobile-heading` | Inter | 16px | 700 | 22px | Section headers |
| `mobile-tab` | Inter | 12px | 500 | 16px | Tab labels, bottom nav |

#### Spacing

Use an 8px base grid. Common values: 4px, 8px, 12px, 16px, 24px, 32px.

#### Colors

Reuse existing theme tokens from `theme.css`. No new color palette for mobile. The gold accent (`--primary: #ffb800`), surface hierarchy, and data colors (red up / green down) remain shared.

### 5. Motion And Transition Specification

All mobile transitions must follow a consistent motion language:

| Transition | Animation | Duration | Easing |
|------------|-----------|----------|--------|
| Bottom tab to page | Crossfade | 150ms | `ease-out` |
| List row to detail push | Slide from right | 250ms | `cubic-bezier(0.2, 0, 0, 1)` |
| Bottom sheet open | Slide up | 250ms | `cubic-bezier(0.2, 0, 0, 1)` |
| Bottom sheet close | Slide down | 200ms | `ease-in` |
| Search sheet open | Slide down from top | 200ms | `ease-out` |
| Filter/sort toggle | Height expand | 200ms | `ease-out` |
| Pull to refresh (future) | Spring | 300ms | `spring(1, 80, 10)` |
| Skeleton loading | Pulse shimmer | 1.5s | `ease-in-out`, infinite |

Use `prefers-reduced-motion: reduce` to disable all non-essential animations.

### 6. Performance Budget

| Metric | Target | Measurement |
|--------|--------|-------------|
| Initial JS bundle (gzipped) | < 350KB | `npm run build` output |
| First Contentful Paint on 4G | < 2.0s | Lighthouse mobile simulation |
| Largest Contentful Paint | < 3.0s | Lighthouse mobile simulation |
| Per-phase chunk size delta | < 15KB growth | Compare before/after build |
| Mobile list render (1600 rows) | < 100ms | React DevTools profiler |

After each phase, run `npm run build` and compare chunk sizes against baseline. Lazy-load chart, statistics, and snapshot modules.

## Phase 0 - Foundations

Phase 0 happens before visible mobile feature work.

### Scope

- Add `viewport-fit=cover` to `frontend/index.html`.
- Replace mobile-sensitive `h-screen`/`100vh` usage with `dvh` or shell-based flex sizing where appropriate. Critical file: `frontend/src/components/layout/TerminalLayout.tsx` line 11 currently uses `h-screen`.
- Add safe-area CSS utilities to `frontend/src/index.css`: `padding-bottom: env(safe-area-inset-bottom)`.
- Consolidate mobile breakpoint hooks: remove `frontend/src/components/ui/ui/use-mobile.ts`, migrate its consumer `frontend/src/components/ui/ui/sidebar.tsx` to `frontend/src/lib/hooks/useIsMobile.ts` or `useViewportMode.ts`.
- Add `frontend/src/lib/hooks/useViewportMode.ts` if `useIsMobile.ts` is not extended in place.
- Adapt `frontend/src/components/ui/ui/drawer.tsx` or add `frontend/src/components/ui/mobile/MobileSheet.tsx` as the single sheet wrapper.
- Add mobile design tokens to `index.css` (touch target classes, spacing utilities, bottom sheet base styles).
- Set up Playwright baseline: create smoke scripts for desktop and mobile viewports.
- Record baseline production bundle size.
- Fix highly visible mojibake in metadata and hard-coded UI strings.
- Replace hover-only language/currency menus on auth pages with tap/click controlled menus.
- Document deprecated navigation/header components so future work does not edit unused UI.

### Required File Touches

Phase 0 should be limited to foundations and QA harness work.

- Modify: `frontend/index.html` for `viewport-fit=cover`.
- Modify: `frontend/src/index.css` for safe-area, mobile tokens, `dvh` helpers, touch utilities, reduced-motion helpers.
- Modify: `frontend/src/components/layout/TerminalLayout.tsx` to remove `h-screen`.
- Modify: `frontend/src/App.tsx` and `frontend/src/components/auth/ProtectedRoute.tsx` only if their loading shells need `dvh`.
- Modify: `frontend/src/pages/Login.tsx`, `frontend/src/pages/Register.tsx`, and `frontend/src/pages/ForgotPassword.tsx` only for tap-controlled language menus and viewport/safe-area issues.
- Modify: `frontend/src/components/ui/ui/sidebar.tsx` to remove the duplicate hook import.
- Delete: `frontend/src/components/ui/ui/use-mobile.ts` after migration.
- Modify or create: one shared sheet wrapper based on `frontend/src/components/ui/ui/drawer.tsx`.
- Create: `frontend/playwright.config.ts`.
- Create: `frontend/tests/smoke-desktop.spec.ts`.
- Create: `frontend/tests/smoke-mobile.spec.ts`.
- Create: `frontend/scripts/record-bundle-baseline.ts` or equivalent script that writes `output/bundle-baseline.json`.
- Modify: `frontend/package.json` scripts for Playwright smoke and full local test execution.

### Required Package Scripts

Phase 0 must add or verify these scripts:

```json
{
  "test": "tsx tests/run-all.ts",
  "test:unit": "tsx tests/run-all.ts",
  "test:smoke:desktop": "playwright test tests/smoke-desktop.spec.ts",
  "test:smoke:mobile": "playwright test tests/smoke-mobile.spec.ts",
  "bundle:baseline": "tsx scripts/record-bundle-baseline.ts"
}
```

If `tests/run-all.ts` is not created, `npm test` must still run every existing `frontend/tests/*.test.ts` file, not only the current subset.

### Playwright Harness Requirements

- Add `@playwright/test` as a dev dependency if it is not already installed.
- Use `webServer` in `frontend/playwright.config.ts` to run `npm run dev -- --host 127.0.0.1`.
- Use `baseURL: http://127.0.0.1:5173`.
- Save screenshots under `output/playwright/desktop/` and `output/playwright/mobile/`.
- Smoke tests should verify shell render, route navigation, lack of obvious horizontal page overflow, and screenshot capture. They should not fail solely because backend data is unavailable unless the route crashes.
- If backend-backed routes need data for meaningful screenshots, document the required local backend command in the phase implementation plan.

### Desktop Regression Rules

- Desktop header, nav, Market, Screener, Company, Statistics, Snapshot, Policy must look equivalent after Phase 0.
- Any desktop-visible text encoding changes must be correct Unicode, not rewritten copy.

### Acceptance Criteria

- Production build passes.
- `npm test` runs every existing frontend test and passes.
- `npm run lint` passes or any pre-existing lint failures are documented before changes and unchanged after changes.
- No visible mojibake in page title, app metadata, auth placeholders, stock table footer, and common loading/error messages.
- iOS safe-area does not cover bottom nav or sheets.
- Auth language selectors work by tap/click.
- There is one canonical app-level mobile breakpoint hook and, if created, one canonical viewport-mode hook.
- `frontend/src/components/ui/ui/use-mobile.ts` no longer exists.
- Playwright desktop smoke passes for `/market`, `/screener`, `/stocks/FPT`, `/statistics`.
- Playwright mobile smoke passes for `/market`, `/screener`, `/stocks/FPT`, `/statistics`.
- Baseline bundle size recorded in `output/bundle-baseline.json`.
- Mobile design token classes exist in CSS.

## Phase 1 - Mobile Shell And Navigation

### Scope

Refactor the app shell so mobile has clear navigation without crowding the bottom bar.

Components:

- `TerminalLayout`
- `TerminalHeader`
- `MobileBottomTabs` (refactor existing, currently 8 tabs)
- New `MobileMoreSheet`
- New `MobileSearchOverlay`

### Design

#### Bottom Navigation: 4 Primary Tabs

The current `MobileBottomTabs` renders 8 tabs (Market, Company, Screener, Statistics, Macro, Big Snapshot, Policy, About me). This must be reduced to 4 tabs based on user priority:

| Tab | Icon | Destination | Rationale |
|-----|------|-------------|-----------|
| **Watchlist** | Star | `/market?view=watchlist` | Most frequent mobile action. Trading apps universally lead with watchlist. |
| **Market** | BarChart3 | `/market?view=market` | Full market overview with exchange tabs. |
| **Screener** | SlidersHorizontal | `/screener` | Core screening workflow. |
| **More** | Menu | Opens `MobileMoreSheet` | Access to secondary pages. |

Company detail is always a drill-down (tap ticker from any list), not a primary tab. Chart is accessible from Company detail. Statistics, Macro, Snapshot, Policy, About are in the More sheet.

The More tab is active when the current route is `/statistics`, `/macro`, `/snapshot`, `/policy`, `/about`, `/profile`, `/login`, or `/register`.

#### More Sheet Contents

Use `More` as the bottom-tab label. Use `Explore` as the sheet title.

Contents organized by section:

- **Analysis**: Statistics, Macro, Big Snapshot.
- **Reference**: Policy.
- **Account**: Profile/login entry, About, Language, Currency.

#### Mobile Header

The 40px desktop header on mobile should:
- Show logo (left).
- Show search trigger icon (right) that opens `MobileSearchOverlay`.
- Show user avatar/login icon (right).
- Hide desktop nav links (`hidden md:flex` is already correct in `TerminalHeader`).
- Hide currency/language selectors (move to More sheet Account section).

#### Mobile Search

Current: narrow input in 40px header (80px to 140px on focus). This is unusable for ticker entry on mobile.

New `MobileSearchOverlay`:
- Full-width overlay or sheet triggered by search icon tap.
- Auto-focus input on open.
- Show recent tickers from `useRecentStore`.
- Show matching results as user types (if search index exists) or simple Enter-to-navigate.
- Close on submit, backdrop tap, or explicit close button.
- Keyboard: virtual keyboard pushes overlay content up, not behind.
- Phase 1 ships `mode="navigate"` only. Phase 2 adds `mode="filter"` for Market/Screener list filtering.

#### Gestures

- Swipe right on a page to go back (handled by browser, do not conflict).
- Pull-to-refresh is deferred. Do not implement it in Phase 1.

### Shared Logic

Base navigation routes remain unchanged. Market view state uses the `view` query parameter described in Locked Decisions. Recent ticker logic from `useRecentStore` remains shared.

### Required File Touches

- Modify: `frontend/src/components/layout/MobileBottomTabs.tsx`.
- Modify: `frontend/src/components/layout/TerminalHeader.tsx`.
- Create: `frontend/src/components/layout/MobileMoreSheet.tsx`.
- Create: `frontend/src/components/layout/MobileSearchOverlay.tsx`.
- Use: shared mobile sheet wrapper from Phase 0 for More sheet and any sheet-style search overlay.
- Modify: `frontend/src/pages/MarketPage.tsx` only enough to understand `view=watchlist|market` for bottom-nav active state and future Phase 2 integration. Do not rewrite Market content in Phase 1.
- Add route/search helpers only if they prevent duplication across `MobileBottomTabs`, `MobileMoreSheet`, and `MarketPage`.

### Desktop Regression Rules

- Desktop `TerminalHeader` nav remains unchanged except for internal refactor boundaries.
- Desktop `StatusBar` behavior remains unchanged.

### Acceptance Criteria

- Mobile bottom nav has exactly 4 visible tabs.
- Active route is obvious and exposes `aria-current="page"` for link tabs.
- Watchlist and Market tabs can both be active correctly because they use distinct `view` query parameters.
- Bottom nav icons and labels meet 44x44px minimum tap target.
- Header search opens and closes on mobile by tap, supports Enter submit to `/stocks/{ticker}`, and does not affect desktop search.
- Bottom nav respects `env(safe-area-inset-bottom)`.
- More sheet opens from bottom, contains all secondary pages, has section headers.
- More sheet uses the shared Drawer/MobileSheet primitive.
- Currency and language controls remain available on mobile through the More sheet Account section.
- Playwright mobile smoke passes for shell navigation.
- Desktop Playwright smoke unchanged.
- Bundle size delta < 15KB.

### Accessibility

- Bottom nav: `role="navigation"`, `aria-label="Main navigation"`.
- More sheet: focus trapped when open, Escape key closes.
- Search overlay: `role="search"`, auto-focus on open, Escape to close.
- All interactive elements have visible focus indicators.

## Phase 2 - Stock Dataset Model And Market Mobile List

### Scope

Refactor stock data/table logic before creating mobile-specific stock presentation.

Components and hooks:

- Existing `frontend/src/components/screener/StockTable.tsx`
- New `frontend/src/components/screener/useStockDataset.ts`
- New `frontend/src/components/screener/StockDesktopTable.tsx` (receives extracted presentation from `StockTable`)
- New `frontend/src/components/screener/StockMobileList.tsx`
- New `frontend/src/components/screener/StockMobileRow.tsx`
- Shared stock row action helpers

### Design

Extract from `StockTable` into `useStockDataset`:

- API query integration via `useStocks`.
- Normalization from API rows to stock display rows.
- Search/filter/sort state integration.
- Count updates.
- Formatting dependencies where possible.
- Loading/error/empty state model.

The shared model should expose a stable shape similar to:

```ts
interface StockDisplayRow {
  ticker: string;
  companyName: string;
  exchange: string;
  sectorName: string;
  marketCap: number;
  change1d: number | null;
  change5d: number | null;
  turnoverRate: number | null;
  freeFloatTurnoverRate: number | null;
  lastUpdated: string | null;
}

interface StockDatasetModel {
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

Exact names can change in the implementation plan, but desktop and mobile must import the same model and the same normalization helpers.

Keep desktop table behavior in `StockDesktopTable`:

- Virtualized rows.
- Sticky frozen columns.
- Existing horizontal scroll and synchronized header.
- Current desktop row heights and footer behavior.

Create `StockMobileList`:

- Virtualized list (required: Market can have 1600+ stocks).
- Each row is a 64px-height tap target linking to company detail.
- Row layout:

```text
+----------------------------------------------+
| [FPT]  FPT Corp.                    +2.34%  |
|  HOSE  Technology         MC: 120.5T  star  |
+----------------------------------------------+
```

- Primary line: ticker (bold), company name (truncated), 1D change (colored).
- Secondary line: exchange badge, sector, one key metric (market cap by default).
- Watchlist star on right edge (44x44px target).
- Tap row: navigate to `/stocks/{ticker}`.
- Swipe left actions are deferred.

#### Watchlist View

- Market page on mobile defaults to showing the user's watchlist only when authenticated, watchlist data has loaded, and at least one watched ticker exists.
- Explicit `/market?view=watchlist` always opens the watchlist view.
- If unauthenticated, explicit watchlist view shows a sign-in prompt and a secondary "Browse Market" action.
- If authenticated but watchlist is loading, show a compact skeleton state.
- If authenticated and watchlist is empty, show an empty watchlist state with "Browse Market" and search/add guidance.
- "Browse Market" sets `view=market`.
- Tab bar at top of Market: `Watchlist | HOSE | HNX | UPCOM`.
- `HOSE`, `HNX`, and `UPCOM` set `view=market` and the selected exchange filter.

#### Sort And Filter (Mobile)

- Sort: tap column header equivalent opens a sort bottom sheet listing available sort fields.
- Search: uses `MobileSearchOverlay mode="filter"` from Phase 1/2, filtering the current list through the shared model.

Market mobile should use the same column visibility preference model, but interpret it as mobile summary fields rather than a literal table column list.

### Shared Logic

Sorting and filtering must live in the shared model. Mobile and desktop may render sort controls differently, but must write to the same ordering state.

### Required File Touches

- Modify: `frontend/src/components/screener/StockTable.tsx` by extracting model logic while keeping the exported default compatible.
- Create: `frontend/src/components/screener/useStockDataset.ts`.
- Create: `frontend/src/components/screener/stockDisplayModel.ts` if pure normalization/formatting helpers need tests.
- Create: `frontend/src/components/screener/StockDesktopTable.tsx`.
- Create: `frontend/src/components/screener/StockMobileList.tsx`.
- Create: `frontend/src/components/screener/StockMobileRow.tsx`.
- Modify: `frontend/src/pages/MarketPage.tsx` for `view` query handling and mobile list rendering.
- Modify: `frontend/src/components/layout/MobileBottomTabs.tsx` only if active state needs adjustment after real Market view wiring.
- Modify or create tests under `frontend/tests/` for stock normalization, query/view parsing, and watchlist view fallback behavior.

### Desktop Regression Rules

- Desktop `MarketPage` and existing `StockTable` visual layout must remain equivalent.
- Existing sort behavior must remain equivalent.
- Existing column picker desktop behavior must remain equivalent.

### Acceptance Criteria

- No duplicate data normalization logic between desktop table and mobile list.
- Market mobile list renders 1600 rows without jank (virtualized).
- Market mobile no longer requires horizontal scroll for common fields.
- Watchlist tab is the default view on mobile Market (when user has watchlist items).
- Unauthenticated and empty-watchlist states are handled without crashing or showing a blank list.
- Each row tap target is minimum 44px height.
- Watchlist star has a 44x44px target and does not trigger row navigation when tapped.
- Desktop Market screenshot matches baseline except for intentional internal refactor with no visible change.
- Build, lint, frontend tests, and Playwright desktop/mobile smoke pass.
- Bundle size delta < 15KB.

### Accessibility

- List items: proper `role="listitem"` or semantic `<li>`.
- Watchlist star: `aria-label="Add {ticker} to watchlist"` / `"Remove {ticker} from watchlist"`.
- Sort sheet: `role="dialog"`, `aria-label="Sort options"`.
- Color-coded change values must also include directional text or icon (not color-only).

## Phase 3 - Screener Mobile Filters

### Scope

Refactor screener filter UI so mobile uses a touch-native filter workflow while desktop keeps the workbench.

Components:

- `frontend/src/pages/Screener.tsx`
- `frontend/src/components/screener/FilterWorkbench.tsx`
- New `frontend/src/components/screener/MobileFilterSheet.tsx`
- `frontend/src/components/screener/ICBFilterDropdown.tsx`
- New `frontend/src/components/screener/MobileICBDrilldown.tsx`

### Design

Desktop keeps `FilterWorkbench`.

Mobile uses `MobileFilterSheet`:

- Opens as bottom sheet (85% snap).
- Category tabs at top: segmented control for General, Technical, Ratios.
- One filter per vertical row. Each row: label left, control right.
- Range controls stack vertically (label, then slider/inputs below).
- Apply, Clear, and Close actions sticky at the bottom of the sheet.
- Active filter count badge visible on the filter trigger button.

ICB mobile should not use cascading columns. It should use drill-down navigation:

- Level 1 list (full-width rows, 48px height each).
- Tap level: slide to next level (slide-from-right animation).
- Breadcrumb trail at top with back button.
- Clear and Apply actions sticky at bottom.

#### Screener Results (Mobile)

Screener results on mobile reuse `StockMobileList` from Phase 2. The same shared model, same row component, same sort sheet.

### Shared Logic

Filter state remains in `filterStore`. Mobile and desktop must call the same setters.

The mobile filter sheet must not introduce a second filter state tree. It may keep temporary draft state while the sheet is open, but Apply must write through `filterStore`, and Clear must call the same reset/clear methods used by desktop.

### Required File Touches

- Modify: `frontend/src/pages/Screener.tsx` to branch presentation by viewport while keeping shared result logic.
- Modify: `frontend/src/components/screener/FilterWorkbench.tsx` only for extracting reusable filter metadata or controls. Do not redesign desktop workbench.
- Create: `frontend/src/components/screener/MobileFilterSheet.tsx`.
- Create: `frontend/src/components/screener/MobileICBDrilldown.tsx`.
- Reuse: `frontend/src/components/screener/StockMobileList.tsx` and `useStockDataset.ts` from Phase 2 for mobile results.
- Modify: `frontend/src/lib/store/filterStore.ts` only if an existing setter/reset primitive is missing; keep backward compatibility.
- Add tests for active filter count, Apply/Clear behavior, and ICB level selection through the shared store.

### Desktop Regression Rules

- Desktop Screener filter workbench remains visually equivalent.
- Existing desktop ICB cascade remains available.

### Acceptance Criteria

- Mobile filter sheet has no horizontal overflow at 360px.
- ICB selection is possible by touch through all levels.
- ICB drill-down animation is smooth (slide, not jump).
- Applying and clearing filters updates the same result count as desktop.
- Filter trigger button shows active filter count badge.
- All filter controls meet 44x44px minimum target.
- Desktop Screener screenshot matches baseline.
- Build, lint, frontend tests, and Playwright desktop/mobile smoke pass.
- Bundle size delta < 15KB.

### Accessibility

- Filter sheet: focus trapped, `role="dialog"`, `aria-label="Filter options"`.
- Range sliders: `aria-valuemin`, `aria-valuemax`, `aria-valuenow`, `aria-label`.
- ICB drill-down: `aria-label` on back button, breadcrumb uses `aria-current`.
- Active filter count announced via `aria-live="polite"` region.

## Phase 4 - Company Detail And Chart Mobile Workflow

> **Effort Warning**: `CompanyDetail.tsx` is 1,788 lines (118KB) with approximately 30 imports and approximately 50 state/effect hooks. This phase is the most complex and is split into three sub-phases.

### Phase 4a - State Extraction

#### Scope

Extract shared state and data loading from `CompanyDetail.tsx` without changing any visual output.

#### Design

Create the following hooks/modules:

- `frontend/src/pages/company/useCompanyData.ts`: company info fetch, loading, error.
- `frontend/src/pages/company/useCompanyChartState.ts`: timeframe, price mode, indicator configs, drawing state.
- `frontend/src/pages/company/useCompanyTabs.ts`: active tab, tab navigation logic.

`CompanyDetail.tsx` shrinks by extracting state but keeps the same JSX. This is a pure refactor.

#### Required File Touches

- Modify: `frontend/src/pages/CompanyDetail.tsx`.
- Create: `frontend/src/pages/company/useCompanyData.ts`.
- Create: `frontend/src/pages/company/useCompanyChartState.ts`.
- Create: `frontend/src/pages/company/useCompanyTabs.ts`.
- Create pure helper files under `frontend/src/pages/company/` only when they remove meaningful logic from `CompanyDetail.tsx`.
- Add tests for pure helpers where extraction changes data shaping or tab logic.

#### Acceptance Criteria

- `CompanyDetail.tsx` shrinks below 1,200 lines.
- No `window.innerWidth` direct checks remain in the file (line 1148 fix).
- Desktop Company page screenshot identical.
- All existing functionality preserved.
- Build, lint, frontend tests, and desktop Playwright smoke pass.

---

### Phase 4b - Chart Mobile Controls

#### Scope

Make chart controls usable on mobile touch devices.

#### Design

Mobile chart:

- Chart remains full-width and gets priority vertical space (minimum 340px, computed via container, not hardcoded pixel check).
- Timeframe controls: compact horizontal scroll of pill buttons (`1D`, `1W`, `1M`, `3M`, `1Y`, `All`).
- Price mode toggle: segmented control below timeframe.
- Indicator tools: tap "Indicators" button opens a bottom sheet (85% snap) with toggle list.
- Drawing tools: tap "Draw" button opens a bottom sheet with tool grid.
- Hover-only drawing flyouts are replaced with tap-to-select on touch.

Chart touch interactions:

- Single finger pan: horizontal scroll through time.
- Pinch: zoom time axis.
- Long press: show crosshair at point (replaces hover crosshair).
- Two-finger vertical drag: optional; implement only if lightweight-charts supports it without custom fragile gesture code.

Watchlist/index sidebar on chart-only view: becomes a slide-in drawer on mobile.

#### Required File Touches

- Modify: `frontend/src/pages/CompanyDetail.tsx`.
- Modify: `frontend/src/components/company/CandleVolumeChart.tsx` for touch-safe chart interaction and removal of direct viewport checks.
- Create: `frontend/src/components/company/chart/MobileChartToolbar.tsx`.
- Create: `frontend/src/components/company/chart/MobileIndicatorSheet.tsx`.
- Create: `frontend/src/components/company/chart/MobileDrawingSheet.tsx`.
- Create: `frontend/src/components/company/chart/MobileChartSidebarDrawer.tsx` if chart-only watchlist/index sidebar is still rendered on mobile.
- Reuse: shared Drawer/MobileSheet primitive from Phase 0.
- Add tests for chart state helpers if control state is extracted outside React.

#### Acceptance Criteria

- Mobile chart controls are usable without hover.
- Chart height is stable across 360px, 390px, 430px widths (container-based, not hardcoded).
- Long press crosshair works on touch.
- If long-press crosshair cannot be implemented reliably in lightweight-charts, provide an explicit tap-to-inspect fallback and document the limitation in the phase notes.
- Desktop chart toolbar, drawing toolbar, side panels, and tab layout remain equivalent.
- Desktop Company and Chart screenshots match baseline.
- Build, lint, frontend tests, and Playwright desktop/mobile smoke pass.

---

### Phase 4c - Company Tabs Mobile

#### Scope

Organize Company Detail tabs for mobile reading.

#### Design

Refactor `CompanyDetail` into smaller section components:

- `frontend/src/pages/company/CompanyHeader.tsx` (ticker, price, change, exchange badge, watchlist).
- `frontend/src/pages/company/CompanyTabBar.tsx` (horizontal scroll tabs on mobile, standard tabs on desktop).
- `frontend/src/pages/company/CompanyChartSection.tsx`
- `frontend/src/pages/company/CompanyFundamentalSection.tsx`
- `frontend/src/pages/company/CompanyFinancialsSection.tsx`
- `frontend/src/pages/company/CompanyHealthSection.tsx`
- `frontend/src/pages/company/CompanyProfileSection.tsx`
- `frontend/src/pages/company/CompanyDividendsSection.tsx`
- `frontend/src/pages/company/CompanyEventsSection.tsx`

Mobile Company layout:

- Header is sticky at top with price and change.
- Tabs scroll horizontally (`Chart | Fundamentals | Financials | Health | Profile | Dividends | Events`).
- Active tab content renders below.
- Tab indicator animates to active position.

#### Required File Touches

- Modify: `frontend/src/pages/CompanyDetail.tsx`.
- Create the section components listed above under `frontend/src/pages/company/`.
- Move JSX in small increments; do not combine this with new data-fetching behavior.
- Add tests only for extracted pure tab/section selection helpers. Use Playwright screenshots for visual equivalence.

#### Acceptance Criteria

- `CompanyDetail.tsx` is below 400 lines (container + routing only).
- Mobile tabs scroll horizontally without overflow.
- Tab switch is instant (no loading state between tabs unless data fetch needed).
- Desktop layout unchanged.
- Build, lint, frontend tests, and Playwright desktop/mobile smoke pass.
- Bundle size delta < 20KB (this phase creates more files).

### Phase 4 Accessibility (All Sub-Phases)

- Chart: provide `aria-label` describing current price and change for screen readers.
- Tab bar: `role="tablist"`, tabs use `role="tab"`, `aria-selected`.
- Drawing/indicator sheets: focus trapped, `role="dialog"`.
- Long-press crosshair: announce value via `aria-live` region.

## Phase 5 - Statistics And Snapshot Mobile Patterns

### Scope

Apply mobile-specific information hierarchy to data-dense secondary pages.

Components:

- `frontend/src/pages/StatisticsPage.tsx`
- `frontend/src/components/statistics/FootprintTab.tsx`
- `frontend/src/components/statistics/FactorICTab.tsx`
- `frontend/src/components/statistics/MoneyFlowTab.tsx`
- `frontend/src/components/statistics/MicrostructureTab.tsx`
- `frontend/src/components/statistics/DerivativesTab.tsx`
- `frontend/src/pages/BigSnapshotPage.tsx`
- `frontend/src/components/snapshot/*`

### Design

Statistics mobile:

- Tab selector: horizontal scrolling pill tabs (reuse pattern from Phase 4c Company tabs).
- Ranking tables become list/card rows with condensed metrics.
- Hover tooltips become tap-to-detail: tap a data point opens inline expansion or mini bottom sheet.
- Secondary panels (e.g., MoneyFlow tooltip) use positioned cards instead of absolute tooltips, clamped to viewport.

Snapshot mobile:

- Keep compact tables where they already work.
- Add summary row/card views for Top10 and sector detail if horizontal scroll remains necessary for primary reading.
- Ensure charts and range bars have non-overlapping labels at 360px.

### Shared Logic

Data hooks remain shared. Only presentation changes.

### Required File Touches

- Modify: `frontend/src/pages/StatisticsPage.tsx` for mobile tab selector.
- Modify statistics tab components only where mobile presentation or touch fallback is needed.
- Create shared statistic mobile row/card components only if at least two tabs reuse them.
- Modify: `frontend/src/pages/BigSnapshotPage.tsx` and `frontend/src/components/snapshot/*` only for mobile overflow/summary presentation.
- Add tests for pure view-model helpers if data shaping is extracted. Use Playwright screenshots for visual QA.

### Desktop Regression Rules

- Existing desktop Statistics tabs remain visually equivalent.
- Existing desktop Snapshot section layout remains visually equivalent.

### Acceptance Criteria

- Statistics tabs can be switched without cramped labels on 360px.
- Common ranking views do not require horizontal scroll.
- Tap-to-detail works for data points that previously required hover.
- Desktop screenshots match baseline.
- Build, lint, frontend tests, and Playwright desktop/mobile smoke pass.
- Bundle size delta < 15KB.

### Accessibility

- Tab bar: same `role="tablist"` pattern as Phase 4c.
- Data tables: proper `<th>` scope attributes.
- Tap-to-detail expansions: `aria-expanded` state.

## QA Strategy

### Required Verification Per Phase

Each phase must run:

- `cd frontend && npm run build` must succeed.
- `cd frontend && npm test` must pass.
- `cd frontend && npm run lint` must pass, unless unchanged pre-existing lint failures are documented in the phase notes.
- `cd frontend && npm run test:smoke:desktop` must pass for changed desktop routes.
- `cd frontend && npm run test:smoke:mobile` must pass for changed mobile routes.
- Bundle size comparison against `output/bundle-baseline.json` must be recorded in the phase notes.

### Playwright Smoke Setup (Phase 0 Deliverable)

Create two Playwright scripts:

- `tests/smoke-desktop.spec.ts`: navigates key routes at 1440x900, captures screenshots.
- `tests/smoke-mobile.spec.ts`: navigates key routes at 390x844 (iPhone), captures screenshots.

Screenshots saved to `output/playwright/desktop/` and `output/playwright/mobile/`.

Required smoke route set after Phase 0:

- Desktop: `/market`, `/screener`, `/stocks/FPT`, `/statistics`, `/snapshot`, `/policy`.
- Mobile: `/market?view=watchlist`, `/market?view=market`, `/screener`, `/stocks/FPT`, `/statistics`.

Later phases should add focused route coverage for the components they change.

### Bundle Baseline Format

`output/bundle-baseline.json` should be machine-readable and include at least:

```json
{
  "createdAt": "2026-07-03T00:00:00.000Z",
  "buildCommand": "npm run build",
  "assets": [
    {
      "file": "assets/index-example.js",
      "bytes": 123456,
      "gzipBytes": 45678
    }
  ],
  "totalJsGzipBytes": 345678
}
```

Per-phase bundle comparison must report `totalJsGzipBytes` before and after, plus the largest changed chunks.

### Viewports

Use these viewport targets:

- 360x800 Android small.
- 375x667 iPhone SE.
- 390x844 iPhone common.
- 430x932 large phone.
- 768x1024 tablet portrait (touch input).
- 1440x900 desktop baseline.

### Device Testing

At minimum, before considering Phase 1 and Phase 3 complete:

- Test on iOS Safari or a real iPhone if available.
- Test on Android Chrome or a real Android device if available.

Safe-area, address bar collapse, and touch hover behavior cannot be trusted from desktop emulation alone.

### Desktop Regression Gate

For every phase, desktop is considered protected only if:

- The route still builds and loads.
- The primary desktop layout screenshot is visually equivalent.
- Existing interactions still work: navigation, search, sort, filters, chart interactions for touched areas.
- Any visible desktop differences are documented and intentional.
- Playwright desktop smoke passes.

### Accessibility Testing

Per phase, verify:

- All interactive elements reachable by keyboard Tab.
- Bottom sheets trap focus and release on close.
- Color-dependent information has a non-color fallback.
- `prefers-reduced-motion` disables non-essential animations.

## Risks

### Shared Refactor Can Break Desktop

Mitigation: keep extracted model covered by tests, keep desktop presentation equivalent, run Playwright desktop smoke every phase, and compare screenshots.

### Mobile List May Lose Power-User Density

Mitigation: include field customization and expandable detail rows. Keep table mode available if needed as an advanced toggle. However, for the initial release, prioritize the list view since mobile power users are rare and desktop is always available.

### CompanyDetail Rewrite Is High Risk (Phase 4)

Mitigation: Phase 4 is split into 4a/4b/4c. Each sub-phase has its own desktop regression check. Phase 4a is a pure state extraction with zero visual change, providing a safe checkpoint.

### Chart Touch Interactions Are Hard To Spec Up Front

Mitigation: implement chart mobile tools iteratively after a small wireframe and device test. Keep desktop chart code path separate where needed. Rely on lightweight-charts built-in touch support where available.

### Bundle Size Can Grow

Mitigation: lazy-load chart-heavy and statistics-heavy modules. After each phase, compare production build chunk sizes against baseline. Budget: less than 15KB growth per phase.

### Inconsistent Motion Across Phases

Mitigation: motion specification is defined up front (Section 5 above). All bottom sheets, page transitions, and sheet animations must use the defined durations and easings. Code review must check motion consistency.

### Playwright Smoke Can Be Noisy Without Backend Data

Mitigation: Phase 0 smoke tests should assert that routes render and screenshots are captured, not that every data table is populated. If a later phase needs populated data to verify layout, the implementation plan must document the backend startup command or fixture/mocking strategy for that phase.

## Post-Launch Decisions

These are intentionally out of scope for the first mobile refactor release:

- Optional mobile Market table mode behind a toggle.
- Pull-to-refresh on Market and Watchlist views.
- Swipe-to-action on stock rows.
- Advanced two-finger chart price-axis scaling if lightweight-charts does not support it cleanly.

Statistics mobile uses pill tabs in the first release for consistency with Company tabs.

## Definition Of Done

The mobile UI refactor is complete when:

- Mobile shell navigation has 4 tabs with More sheet for secondary pages.
- Market mobile supports `/market?view=watchlist` and `/market?view=market`, shows watchlist-first when eligible, and uses a virtualized stock list.
- Screener mobile filters work via touch-native bottom sheet.
- Company chart controls are usable without hover, with long-press crosshair.
- Company detail sections are extracted into focused components.
- Statistics primary workflows have mobile-appropriate presentation.
- Desktop UI has no unintended visual or behavioral regression (verified by Playwright).
- Shared stock/filter logic is not duplicated across mobile and desktop views.
- Safe-area and dynamic viewport issues are handled.
- Hover-only critical interactions have mobile alternatives.
- All bottom sheets trap focus and are keyboard-dismissible.
- `prefers-reduced-motion` is respected.
- Color-dependent data has non-color fallback.
- Production build and frontend tests pass.
- Lint and Playwright desktop/mobile smoke pass.
- Bundle size is within budget.
- Mobile Playwright smoke screenshots exist for the primary routes.

## Implementation Plan Handoff

Before code changes for any phase, create a plan file under `docs/superpowers/plans/` with:

- Exact files to modify or create.
- One task per focused change.
- The failing or protective test to write first when logic changes.
- Exact verification commands and expected results.
- A desktop regression checkpoint after any shared refactor.
- A bundle comparison step.
- A short rollback note for high-risk shared changes.

The plan for Phase 0 must be written before implementation starts. Later phase plans should be created only after the previous phase passes its Definition of Done.

## Implementation Order

1. Phase 0: foundations, tokens, Playwright baseline, hook consolidation.
2. Phase 1: shell, 4-tab navigation, search overlay, More sheet.
3. Phase 2: shared stock dataset model, Market mobile list, watchlist-first.
4. Phase 3: Screener mobile filters.
5. Phase 4a: CompanyDetail state extraction (pure refactor).
6. Phase 4b: chart mobile controls.
7. Phase 4c: company tabs mobile.
8. Phase 5: Statistics/Snapshot.

This order intentionally moves technical foundations earlier and delays the highest-interaction chart work until the mobile shell and stock list patterns are stable. Phase 4 is the largest effort and is subdivided to reduce risk.
