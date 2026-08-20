# Project: TRADINGWEB 10JQKA Terminal UI Redesign

## Architecture
Frontend-only visual redesign of a React/TypeScript/Vite trading platform.
No backend changes. All data fetching hooks, Zustand stores, and routing remain intact.
Only the presentation layer (CSS, component JSX/TSX templates, layout) changes.

### Tech Stack
- React 19 + TypeScript 5.9 + Vite 7
- Styling: CSS variables + Tailwind CSS 4
- State: Zustand 5 (authStore, currencyStore, filterStore, languageStore, etc.)
- Data: @tanstack/react-query 5
- Router: react-router-dom 7
- Charts: lightweight-charts 5, recharts 3
- UI primitives: Radix UI

### Design References
- `docs/ui-concept/DESIGN_SYSTEM.md` — Color tokens, typography, spacing, component patterns
- `docs/ui-concept/market.html` — Market page concept
- `docs/ui-concept/company-detail.html` — Company detail concept
- `docs/ui-concept/screener.html` — Screener concept
- `docs/ui-concept/statistics.html` — Statistics concept
- `docs/ui-concept/macro.html` — Macro heatmap concept
- `docs/ui-concept/policy.html` — Policy page concept

### Color Convention (CRITICAL)
- RED (#ff3b30) = PRICE UP ⬆️
- GREEN (#00c853) = PRICE DOWN ⬇️
- This is the Chinese stock market convention, OPPOSITE of Western convention

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| 1 | Design System Foundation | CSS variables/tokens from DESIGN_SYSTEM.md, global styles, fonts, scrollbar, terminal utility classes | none | PLANNED |
| 2 | Global Layout & Navigation | Terminal header (40px), bottom status bar, mobile bottom tabs, language/currency selectors | M1 | PLANNED |
| 3 | All 6 Page Redesigns | Market, CompanyDetail, Screener, Statistics, Macro, Policy pages | M1, M2 | PLANNED |
| 4 | Build Verification | `npm run build` succeeds with zero errors, visual sanity check | M1, M2, M3 | PLANNED |

## Milestone Details

### M1: Design System Foundation
**Files to modify:**
- `frontend/src/styles/theme.css` — Replace CSS variables with terminal tokens
- `frontend/src/index.css` — Add JetBrains Mono import, terminal base styles

**Deliverables:**
- All CSS variables from DESIGN_SYSTEM.md implemented
- Terminal scrollbar styles
- Base typography (JetBrains Mono for data, Inter for labels)
- Utility classes for heatmap cells, table grids, data colors

### M2: Global Layout & Navigation
**Files to modify:**
- `frontend/src/components/screener/TopNavBar.tsx` — Replace or rewrite as terminal header
- `frontend/src/components/layout/TopBar.tsx` — May need updates
- `frontend/src/App.tsx` — Wrap routes with new layout component

**Deliverables:**
- 40px terminal header with compact navigation tabs
- Gold (#ffb800) active tab indicator
- Bottom status bar (28px, desktop only)
- Mobile bottom tab bar (< 768px)
- Language/currency selectors preserved

### M3: All 6 Page Redesigns
**Sub-items (each page):**
1. Market Page (`frontend/src/pages/MarketPage.tsx`, `frontend/src/components/screener/StockTable.tsx`)
2. Company Detail (`frontend/src/pages/CompanyDetail.tsx`, company components)
3. Screener (`frontend/src/pages/Screener.tsx`, screener components)
4. Statistics (`frontend/src/pages/StatisticsPage.tsx`)
5. Macro (`frontend/src/pages/MacroPage.tsx`)
6. Policy (`frontend/src/pages/PolicyPage.tsx`)

### M4: Build Verification
- Run `npm run build` in `frontend/`
- Fix any TypeScript or build errors
- Ensure zero errors

## Interface Contracts
### Data Hooks (DO NOT MODIFY)
- `useStocks()` — returns stock data for Market/Screener pages
- `useDailyCandles(ticker)` — returns candle data for CompanyDetail
- `useFinancialReports(ticker)` — returns financial statements
- `useHealthScore(ticker)` — returns health score + radar data
- `useIntradayStatistics()` — returns intraday microstructure data
- `useMacroHeatmap()` — returns macro indicators
- `useCurrencyFormatter()` — currency conversion utility

### Zustand Stores (DO NOT MODIFY)
- `languageStore` — vi/en/cn/tw language switching
- `currencyStore` — VND/USD/RMB/TWD conversion
- `filterStore` — screener filter state
- `authStore` — authentication
- `watchlistStore` — user watchlist
- `uiStore` — UI state

## Code Layout
```
frontend/src/
├── main.tsx              # Entry point
├── App.tsx               # Router + auth init
├── index.css             # Global CSS imports
├── App.css               # App-level styles
├── styles/
│   └── theme.css         # CSS variables + Tailwind theme
├── components/
│   ├── layout/
│   │   └── TopBar.tsx    # Current top bar
│   ├── screener/
│   │   ├── TopNavBar.tsx # Main navigation
│   │   ├── StockTable.tsx# Data grid table
│   │   ├── FilterSidebar.tsx
│   │   ├── FilterToolbar.tsx
│   │   ├── TableToolbar.tsx
│   │   └── ...
│   ├── company/
│   │   ├── CandleVolumeChart.tsx
│   │   ├── FinancialReportTable.tsx
│   │   ├── HealthScoreCard.tsx
│   │   └── OwnershipPieChart.tsx
│   └── ui/               # Radix UI primitives
├── pages/
│   ├── MarketPage.tsx
│   ├── CompanyDetail.tsx  (85KB - largest)
│   ├── Screener.tsx
│   ├── StatisticsPage.tsx
│   ├── MacroPage.tsx
│   └── PolicyPage.tsx
├── lib/
│   ├── api/              # API client
│   ├── hooks/            # Data fetching hooks
│   ├── store/            # Zustand stores
│   ├── i18n/             # Translations
│   └── utils/            # Utilities
└── types/                # TypeScript types
```
