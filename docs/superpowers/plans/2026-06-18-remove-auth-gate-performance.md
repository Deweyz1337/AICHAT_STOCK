# Full Website Performance Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the website feel materially faster by removing the full-app auth gate, enforcing bundle budgets, preventing chart-library leakage into non-chart routes, lazy-loading heavy route/tab code, and cleaning up remaining uncached fetch paths.

**Architecture:** Start with the highest-impact perceived-speed fix: convert auth initialization from a blocking wrapper into a side-effect-only bootstrapper. Then add automated performance budgets, fix build blockers, split vendor chunks by actual runtime need, lazy-load heavy tab/page sections, and migrate remaining raw fetches to React Query. Each phase has a verification gate so performance wins become hard to regress.

**Tech Stack:** React 19, React Router 7, Zustand, Axios interceptors, TanStack React Query, TypeScript, Node `assert` tests via `tsx`.

---

## Current Context

`frontend/src/App.tsx` currently renders `<AuthInit>` around the entire `TerminalLayout`. `AuthInit` reads `useAuthStore(state => state.isLoading)` and returns a full-screen spinner until `refreshToken()` and `fetchMe()` finish. That means public routes such as `/market`, `/screener`, `/stocks/:ticker`, `/statistics`, `/macro`, `/snapshot`, and `/policy` are blocked by auth network latency.

`frontend/src/lib/store/authStore.ts` starts with `isLoading: true`. This value should remain useful for protected routes and auth-aware controls, but it must no longer block the whole application shell.

`frontend/src/components/auth/ProtectedRoute.tsx` exists but is not used by `App.tsx`. It should become the only place where route content waits for auth bootstrap.

`frontend/src/components/auth/UserMenu.tsx` currently treats `isAuthenticated === false` as unauthenticated and shows the sign-in button. Once the app renders during auth bootstrap, it needs a small neutral loading state to avoid a sign-in flash for users with a valid refresh cookie.

`npm run build` currently runs `tsc -b && vite build` and is blocked by pre-existing TypeScript errors in `FilterWorkbench.tsx` and `LiquidityValuationBlock.tsx`. This plan avoids those unrelated files. Use the targeted `tsx` tests for regression coverage, and use `npx vite build` only when a bundle smoke check is needed before the unrelated TypeScript fixes land.

---

## File Structure

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `frontend/src/lib/auth/bootstrapAuthSession.ts` | Own the singleton background auth bootstrap flow. |
| Modify | `frontend/src/App.tsx` | Remove blocking `AuthInit`, mount background bootstrapper, wrap only protected routes. |
| Modify | `frontend/src/components/auth/ProtectedRoute.tsx` | Use local route-level waiting and preserve attempted destination when redirecting. |
| Modify | `frontend/src/components/auth/UserMenu.tsx` | Show a compact auth-checking placeholder during bootstrap instead of sign-in flicker. |
| Modify | `frontend/src/pages/Login.tsx` | Navigate back to the protected destination after login/2FA when present. |
| Create | `frontend/tests/authBootstrapNonBlocking.test.ts` | Static regression coverage for non-blocking app bootstrap and protected-route redirect behavior. |
| Create | `frontend/tests/performanceBudget.test.ts` | Assert bundle budget, initial HTML preload policy, and chart-vendor route isolation after `vite build`. |
| Modify | `frontend/package.json` | Add the new regression test to `npm run test`. |
| Modify | `frontend/vite.config.ts` | Split chart and UI utility vendor chunks so shared utilities do not pull chart libraries into public route chunks. |
| Modify | `frontend/src/pages/StatisticsPage.tsx` | Lazy-load all statistics sub-tabs instead of statically importing chart-heavy tabs. |
| Modify | `frontend/src/pages/BigSnapshotPage.tsx` | Lazy-load chart-heavy snapshot sections that use Recharts. |
| Modify | `frontend/src/components/screener/FilterWorkbench.tsx` | Remove current TypeScript build blocker before performance budgets depend on `npm run build`. |
| Modify | `frontend/src/components/snapshot/LiquidityValuationBlock.tsx` | Fix current Recharts tooltip typing build blocker. |
| Create | `frontend/src/lib/hooks/useCompanyDetail.ts` | React Query hook for `/companies/:ticker/` with normalized company view model. |
| Create | `frontend/src/lib/hooks/useCompanyOwnership.ts` | React Query hook for `/companies/:ticker/ownership-data/`. |
| Modify | `frontend/src/pages/CompanyDetail.tsx` | Replace remaining raw company/ownership/health fetches and lazy-load non-active tabs. |
| Modify | `frontend/src/lib/store/languageStore.ts` | Add translation loading state/revision for future i18n chunk splitting. |
| Create | `frontend/src/lib/i18n/loadLanguage.ts` | Dynamic import loader for non-Vietnamese dictionaries. |

---

### Task 1: Add Regression Test For Non-Blocking Auth Bootstrap

**Files:**
- Create: `frontend/tests/authBootstrapNonBlocking.test.ts`
- Modify: `frontend/package.json`

- [ ] **Step 1: Create the failing regression test**

Create `frontend/tests/authBootstrapNonBlocking.test.ts` with this exact content:

```ts
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, '..');

function read(path: string): string {
    return readFileSync(resolve(root, path), 'utf8');
}

const app = read('src/App.tsx');
const protectedRoute = read('src/components/auth/ProtectedRoute.tsx');
const userMenu = read('src/components/auth/UserMenu.tsx');
const login = read('src/pages/Login.tsx');

assert.equal(
    app.includes('function AuthInit'),
    false,
    'App.tsx must not define a blocking AuthInit wrapper',
);
assert.equal(
    app.includes('<AuthInit>'),
    false,
    'App.tsx must not wrap the application in AuthInit',
);
assert.ok(
    app.includes('<AuthBootstrapper />'),
    'App.tsx should mount AuthBootstrapper as a side-effect-only component',
);
assert.ok(
    app.includes('<TerminalLayout>'),
    'TerminalLayout should render without waiting for auth bootstrap',
);
assert.ok(
    app.includes('<ProtectedRoute>') && app.includes('<Profile />') && app.includes('<ChangePassword />'),
    'Profile and ChangePassword routes should remain protected locally',
);

assert.ok(
    protectedRoute.includes('useLocation'),
    'ProtectedRoute should preserve the attempted route before redirecting',
);
assert.ok(
    protectedRoute.includes('state={{ from: location }}'),
    'ProtectedRoute should pass the current location to /login',
);
assert.ok(
    protectedRoute.includes('replace'),
    'ProtectedRoute redirect should replace history',
);

assert.ok(
    userMenu.includes('isLoading'),
    'UserMenu should handle the auth bootstrap window explicitly',
);
assert.ok(
    userMenu.includes('auth.checking'),
    'UserMenu should render a compact auth-checking label during bootstrap',
);

assert.ok(
    login.includes('location.state') && login.includes('from?.pathname'),
    'Login should navigate back to the protected destination after success',
);

console.log('auth bootstrap non-blocking coverage ok');
```

- [ ] **Step 2: Run the test and verify it fails**

Run:

```powershell
cd frontend
npx tsx tests/authBootstrapNonBlocking.test.ts
```

Expected: FAIL with an assertion that `App.tsx must not define a blocking AuthInit wrapper`.

- [ ] **Step 3: Add the test to the package script**

Modify `frontend/package.json` so the `test` script becomes:

```json
"test": "tsx tests/i18nSessionFeatures.test.ts && tsx tests/filterStoreExtensions.test.ts && tsx tests/authBootstrapNonBlocking.test.ts"
```

- [ ] **Step 4: Run the full frontend test script and verify the new failure is included**

Run:

```powershell
cd frontend
npm run test
```

Expected: existing tests run first, then the new test fails with the same `AuthInit` assertion.

- [ ] **Step 5: Commit the failing test**

```powershell
git add frontend/tests/authBootstrapNonBlocking.test.ts frontend/package.json
git commit -m "test: cover non-blocking auth bootstrap"
```

---

### Task 2: Extract Background Auth Bootstrap

**Files:**
- Create: `frontend/src/lib/auth/bootstrapAuthSession.ts`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Create the bootstrap helper**

Create `frontend/src/lib/auth/bootstrapAuthSession.ts` with this exact content:

```ts
import { useAuthStore } from '../store/authStore';
import { useWatchlistStore } from '../store/watchlistStore';

let authBootstrapPromise: Promise<void> | null = null;

export function bootstrapAuthSession(): Promise<void> {
    if (!authBootstrapPromise) {
        authBootstrapPromise = (async () => {
            const { refreshToken, fetchMe } = useAuthStore.getState();
            const token = await refreshToken();

            if (!token) {
                return;
            }

            await fetchMe();

            if (useAuthStore.getState().isAuthenticated) {
                void useWatchlistStore.getState().fetchWatchlist();
            }
        })().finally(() => {
            authBootstrapPromise = null;
        });
    }

    return authBootstrapPromise;
}
```

- [ ] **Step 2: Replace blocking auth code in `App.tsx`**

In `frontend/src/App.tsx`, remove:

```tsx
import { useAuthStore } from './lib/store/authStore'
import { useWatchlistStore } from './lib/store/watchlistStore'
```

Add:

```tsx
import ProtectedRoute from './components/auth/ProtectedRoute'
import { bootstrapAuthSession } from './lib/auth/bootstrapAuthSession'
```

Delete the module-level `authBootstrapPromise`, `initializeAuthSession`, and `AuthInit` definitions from `App.tsx`.

Add this component above `export default function App()`:

```tsx
function AuthBootstrapper() {
  useEffect(() => {
    void bootstrapAuthSession()
  }, [])

  return null
}
```

Replace the `App` return with this structure:

```tsx
export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthBootstrapper />
        <TerminalLayout>
          <Suspense fallback={
            <div className="flex items-center justify-center h-full">
              <div className="animate-spin h-6 w-6 border-2 border-primary border-t-transparent rounded-full" />
            </div>
          }>
            <Routes>
              <Route path="/" element={<Navigate to="/market" replace />} />
              <Route path="/market" element={<MarketPage />} />
              <Route path="/chart" element={<CompanyDetail chartOnly />} />
              <Route path="/chart/:ticker" element={<CompanyDetail chartOnly />} />
              <Route path="/screener" element={<Screener />} />
              <Route path="/stocks/:ticker" element={<CompanyDetail />} />
              <Route path="/statistics" element={<StatisticsPage />} />
              <Route path="/macro" element={<MacroPage />} />
              <Route path="/policy" element={<PolicyPage />} />
              <Route path="/snapshot" element={<BigSnapshotPage />} />
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
              <Route
                path="/profile"
                element={
                  <ProtectedRoute>
                    <Profile />
                  </ProtectedRoute>
                }
              />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              <Route
                path="/change-password"
                element={
                  <ProtectedRoute>
                    <ChangePassword />
                  </ProtectedRoute>
                }
              />
            </Routes>
          </Suspense>
        </TerminalLayout>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
```

- [ ] **Step 3: Run the focused regression test**

Run:

```powershell
cd frontend
npx tsx tests/authBootstrapNonBlocking.test.ts
```

Expected: still FAIL because `ProtectedRoute`, `UserMenu`, and `Login` have not been updated yet.

- [ ] **Step 4: Run a Vite build smoke check**

Run:

```powershell
cd frontend
npx vite build
```

Expected: PASS and `dist/index.html` still references only `index`, `vendor-react`, `vendor-data`, and CSS as initial HTML assets. The app may still have large route chunks; this task only removes the auth gate.

- [ ] **Step 5: Commit the non-blocking app bootstrap**

```powershell
git add frontend/src/lib/auth/bootstrapAuthSession.ts frontend/src/App.tsx
git commit -m "perf: run auth bootstrap in the background"
```

---

### Task 3: Localize Protected Route Waiting

**Files:**
- Modify: `frontend/src/components/auth/ProtectedRoute.tsx`

- [ ] **Step 1: Replace `ProtectedRoute.tsx`**

Replace the full file with:

```tsx
import { Navigate, useLocation } from 'react-router-dom'
import { useAuthStore } from '../../lib/store/authStore'

interface Props {
    children: React.ReactNode
}

export default function ProtectedRoute({ children }: Props) {
    const location = useLocation()
    const { isAuthenticated, isLoading } = useAuthStore()

    if (isLoading) {
        return (
            <div className="flex h-full min-h-[320px] items-center justify-center bg-background">
                <div className="flex flex-col items-center gap-3">
                    <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
                    <p className="text-sm text-muted-foreground">Checking session...</p>
                </div>
            </div>
        )
    }

    if (!isAuthenticated) {
        return <Navigate to="/login" replace state={{ from: location }} />
    }

    return <>{children}</>
}
```

- [ ] **Step 2: Run the focused regression test**

Run:

```powershell
cd frontend
npx tsx tests/authBootstrapNonBlocking.test.ts
```

Expected: still FAIL because `UserMenu` and `Login` have not been updated yet.

- [ ] **Step 3: Commit the localized protected-route guard**

```powershell
git add frontend/src/components/auth/ProtectedRoute.tsx
git commit -m "perf: localize auth waiting to protected routes"
```

---

### Task 4: Remove Header Sign-In Flicker During Bootstrap

**Files:**
- Modify: `frontend/src/components/auth/UserMenu.tsx`

- [ ] **Step 1: Read `isLoading` in `UserMenu`**

Change the auth store selector line from:

```tsx
const { user, isAuthenticated, logout } = useAuthStore()
```

to:

```tsx
const { user, isAuthenticated, isLoading, logout } = useAuthStore()
```

- [ ] **Step 2: Add a compact bootstrap placeholder before the unauthenticated branch**

Add this block immediately before `if (!isAuthenticated) {`:

```tsx
if (isLoading) {
    return (
        <div
            className="hidden sm:flex h-7 items-center gap-1.5 border border-[#2a2a2a] px-2 text-xs text-[#d5c4ab]"
            title={t('auth.checking', language) || 'Checking session'}
            aria-label={t('auth.checking', language) || 'Checking session'}
        >
            <div className="h-3 w-3 animate-spin rounded-full border border-[#d5c4ab] border-t-transparent" />
            <span>{t('auth.checking', language) || 'Checking'}</span>
        </div>
    )
}
```

- [ ] **Step 3: Add the new translation key**

In `frontend/src/lib/i18n/translations.ts`, add this entry inside the exported `translations` object near the other `auth.*` keys:

```ts
'auth.checking': {
    vi: 'Đang kiểm tra',
    en: 'Checking',
    cn: '检查中',
    tw: '檢查中',
},
```

- [ ] **Step 4: Add translation coverage to the existing i18n test**

In `frontend/tests/i18nSessionFeatures.test.ts`, add this string to `requiredKeys` near the auth/session keys:

```ts
'auth.checking',
```

- [ ] **Step 5: Run tests**

Run:

```powershell
cd frontend
npx tsx tests/i18nSessionFeatures.test.ts
npx tsx tests/authBootstrapNonBlocking.test.ts
```

Expected: `i18nSessionFeatures.test.ts` PASS. `authBootstrapNonBlocking.test.ts` still FAIL only on the login return-path assertion.

- [ ] **Step 6: Commit the header bootstrap state**

```powershell
git add frontend/src/components/auth/UserMenu.tsx frontend/src/lib/i18n/translations.ts frontend/tests/i18nSessionFeatures.test.ts
git commit -m "perf: avoid sign-in flicker during auth bootstrap"
```

---

### Task 5: Preserve Protected Destination After Login

**Files:**
- Modify: `frontend/src/pages/Login.tsx`

- [ ] **Step 1: Import `useLocation`**

Change:

```tsx
import { Link, useNavigate } from 'react-router-dom'
```

to:

```tsx
import { Link, useLocation, useNavigate } from 'react-router-dom'
```

- [ ] **Step 2: Read the protected return destination**

Add this after `const navigate = useNavigate()`:

```tsx
const location = useLocation()
const locationState = location.state as { from?: { pathname?: string; search?: string } } | null
const from = locationState?.from
const postLoginPath = `${from?.pathname || '/'}${from?.search || ''}`
```

- [ ] **Step 3: Navigate to the return destination after password login**

Change:

```tsx
navigate('/')
```

inside `handleSubmit` after `fetchWatchlist()` to:

```tsx
navigate(postLoginPath, { replace: true })
```

- [ ] **Step 4: Navigate to the return destination after 2FA login**

Change:

```tsx
navigate('/')
```

inside `handle2FASuccess` to:

```tsx
navigate(postLoginPath, { replace: true })
```

- [ ] **Step 5: Run the focused regression test**

Run:

```powershell
cd frontend
npx tsx tests/authBootstrapNonBlocking.test.ts
```

Expected: PASS with `auth bootstrap non-blocking coverage ok`.

- [ ] **Step 6: Commit the login return path**

```powershell
git add frontend/src/pages/Login.tsx
git commit -m "fix: return to protected route after login"
```

---

### Task 6: Phase 1 Verification And Bundle Smoke

**Files:**
- No source edits expected.

- [ ] **Step 1: Run frontend test script**

Run:

```powershell
cd frontend
npm run test
```

Expected:

```text
session i18n feature coverage ok
filter store extensions ok
auth bootstrap non-blocking coverage ok
```

- [ ] **Step 2: Run Vite production bundle smoke**

Run:

```powershell
cd frontend
npx vite build
```

Expected: PASS. The generated `dist/index.html` should contain the main module script and only modulepreload links for baseline vendors, not a full-screen auth gate artifact.

- [ ] **Step 3: Run TypeScript build and record unrelated failures if still present**

Run:

```powershell
cd frontend
npm run build
```

Expected if unrelated TypeScript issues have not been fixed yet:

```text
src/components/screener/FilterWorkbench.tsx(...): error TS6133: 'modeLabel' is declared but its value is never read.
src/components/snapshot/LiquidityValuationBlock.tsx(...): error TS6133: 'lang' is declared but its value is never read.
src/components/snapshot/LiquidityValuationBlock.tsx(...): error TS2322: Type '(val: number) => ...' is not assignable ...
```

If those unrelated errors are already fixed by another change, expected result is PASS.

- [ ] **Step 4: Manual browser smoke**

Run:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open these routes:

```text
http://127.0.0.1:5173/market
http://127.0.0.1:5173/screener
http://127.0.0.1:5173/stocks/FPT
http://127.0.0.1:5173/profile
```

Expected:
- `/market`, `/screener`, and `/stocks/FPT` render the layout immediately without the previous full-screen `Loading...` auth blocker.
- The header may show a compact checking-session indicator briefly.
- `/profile` waits locally while auth bootstrap is pending, then renders for authenticated users or redirects to `/login` for unauthenticated users.
- After logging in from the `/profile` redirect, the app returns to `/profile`.

- [ ] **Step 5: Final commit if verification edits were needed**

If Task 6 required no source edits, skip this step. If verification revealed a small fix in the files touched by this plan, commit it:

```powershell
git add frontend/src/App.tsx frontend/src/lib/auth/bootstrapAuthSession.ts frontend/src/components/auth/ProtectedRoute.tsx frontend/src/components/auth/UserMenu.tsx frontend/src/pages/Login.tsx frontend/src/lib/i18n/translations.ts frontend/tests/authBootstrapNonBlocking.test.ts frontend/tests/i18nSessionFeatures.test.ts frontend/package.json
git commit -m "test: verify non-blocking auth bootstrap"
```

---

### Task 7: Fix Current TypeScript Build Blockers

**Files:**
- Modify: `frontend/src/components/screener/FilterWorkbench.tsx`
- Modify: `frontend/src/components/snapshot/LiquidityValuationBlock.tsx`

- [ ] **Step 1: Remove the unused `modeLabel` local**

In `frontend/src/components/screener/FilterWorkbench.tsx`, delete this line:

```tsx
const modeLabel = t(`filter.mode.${mode}`, language) || mode;
```

No replacement is needed. The `<select>` below already renders the translated options directly.

- [ ] **Step 2: Fix the Recharts formatter type**

In `frontend/src/components/snapshot/LiquidityValuationBlock.tsx`, replace:

```tsx
function ValuationChart({
    title, band, lang,
}: {
    title: string
    band: BigSnapshotValuationBand
    lang: Language
}) {
```

with:

```tsx
function ValuationChart({
    title, band,
}: {
    title: string
    band: BigSnapshotValuationBand
}) {
```

Then replace:

```tsx
formatter={(val: number) => [val?.toFixed(2), chartId]}
```

with:

```tsx
formatter={(val: number | undefined) => [val?.toFixed(2) ?? '-', chartId]}
```

Finally replace the two call sites:

```tsx
<ValuationChart title={t('snap.chart.trailingPE', lang)} band={valuation.pe} lang={lang} />
<ValuationChart title={t('snap.chart.pb', lang)} band={valuation.pb} lang={lang} />
```

with:

```tsx
<ValuationChart title={t('snap.chart.trailingPE', lang)} band={valuation.pe} />
<ValuationChart title={t('snap.chart.pb', lang)} band={valuation.pb} />
```

- [ ] **Step 3: Run TypeScript build**

Run:

```powershell
cd frontend
npm run build
```

Expected: PASS. If new TypeScript errors appear, they must be unrelated to the two known blockers and should be fixed before moving to budget tests, because the performance plan depends on reliable production builds.

- [ ] **Step 4: Commit build blocker fixes**

```powershell
git add frontend/src/components/screener/FilterWorkbench.tsx frontend/src/components/snapshot/LiquidityValuationBlock.tsx
git commit -m "fix: clear frontend build blockers before perf work"
```

---

### Task 8: Add Bundle Performance Budget Test

**Files:**
- Create: `frontend/tests/performanceBudget.test.ts`
- Modify: `frontend/package.json`

- [ ] **Step 1: Create the performance budget test**

Create `frontend/tests/performanceBudget.test.ts` with this exact content:

```ts
import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { gzipSync } from 'node:zlib';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, '..');
const dist = resolve(root, 'dist');
const assets = resolve(dist, 'assets');

assert.ok(existsSync(dist), 'dist/ must exist. Run `npx vite build` before this test.');
assert.ok(existsSync(assets), 'dist/assets must exist. Run `npx vite build` before this test.');

function readDist(path: string): string {
    return readFileSync(resolve(dist, path), 'utf8');
}

function assetFiles(): string[] {
    return readdirSync(assets).filter((name) => name.endsWith('.js'));
}

function gzipKb(fileName: string): number {
    const bytes = readFileSync(resolve(assets, fileName));
    return gzipSync(bytes).length / 1024;
}

function rawKb(fileName: string): number {
    return statSync(resolve(assets, fileName)).size / 1024;
}

function findAsset(prefix: string): string {
    const found = assetFiles().find((name) => name.startsWith(prefix) && name.endsWith('.js'));
    assert.ok(found, `Expected an asset starting with ${prefix}`);
    return found;
}

function assertDoesNotImport(assetPrefix: string, forbiddenFragment: string) {
    const file = findAsset(assetPrefix);
    const content = readFileSync(resolve(assets, file), 'utf8');
    assert.equal(
        content.includes(forbiddenFragment),
        false,
        `${file} must not import ${forbiddenFragment}`,
    );
}

const html = readDist('index.html');
assert.equal(html.includes('vendor-charts-'), false, 'Initial HTML must not preload the combined chart vendor chunk');
assert.equal(html.includes('vendor-lightweight-charts-'), false, 'Initial HTML must not preload lightweight-charts');
assert.equal(html.includes('vendor-recharts-'), false, 'Initial HTML must not preload Recharts');
assert.equal(html.includes('CompanyDetail-'), false, 'Initial HTML must not preload CompanyDetail');

const index = findAsset('index-');
assert.ok(gzipKb(index) <= 110, `Main index gzip budget exceeded: ${gzipKb(index).toFixed(1)} KiB > 110 KiB`);
assert.ok(rawKb(index) <= 340, `Main index raw budget exceeded: ${rawKb(index).toFixed(1)} KiB > 340 KiB`);

assert.equal(assetFiles().some((name) => name.startsWith('vendor-charts-')), false, 'Do not recreate combined vendor-charts');
assert.ok(assetFiles().some((name) => name.startsWith('vendor-recharts-')), 'Expected vendor-recharts chunk');
assert.ok(assetFiles().some((name) => name.startsWith('vendor-lightweight-charts-')), 'Expected vendor-lightweight-charts chunk');

assertDoesNotImport('MarketPage-', 'vendor-lightweight-charts-');
assertDoesNotImport('MarketPage-', 'vendor-recharts-');
assertDoesNotImport('Screener-', 'vendor-lightweight-charts-');
assertDoesNotImport('Screener-', 'vendor-recharts-');

console.log('performance budget coverage ok');
```

- [ ] **Step 2: Add package scripts**

Modify the `scripts` object in `frontend/package.json` so it contains these entries:

```json
"test": "tsx tests/i18nSessionFeatures.test.ts && tsx tests/filterStoreExtensions.test.ts && tsx tests/authBootstrapNonBlocking.test.ts",
"test:perf-budget": "vite build && tsx tests/performanceBudget.test.ts"
```

- [ ] **Step 3: Run the new budget test and verify it fails before chunk work**

Run:

```powershell
cd frontend
npm run test:perf-budget
```

Expected: FAIL because the current build still emits a combined `vendor-charts-*` chunk and non-chart routes can still import chart vendor code.

- [ ] **Step 4: Commit the failing budget test**

```powershell
git add frontend/tests/performanceBudget.test.ts frontend/package.json
git commit -m "test: add frontend performance budget guard"
```

---

### Task 9: Split Chart Vendors And Shared UI Utility Vendors

**Files:**
- Modify: `frontend/vite.config.ts`

- [ ] **Step 1: Replace `manualChunks` with separated chart and UI utility chunks**

In `frontend/vite.config.ts`, replace the current `manualChunks` object with:

```ts
manualChunks: {
  'vendor-react': ['react', 'react-dom', 'react-router-dom'],
  'vendor-data': ['@tanstack/react-query', '@tanstack/react-table', 'zustand', 'axios'],
  'vendor-ui-utils': ['clsx', 'tailwind-merge', 'class-variance-authority'],
  'vendor-lucide': ['lucide-react'],
  'vendor-lightweight-charts': ['lightweight-charts'],
  'vendor-recharts': ['recharts'],
  'vendor-radix': [
    '@radix-ui/react-accordion',
    '@radix-ui/react-alert-dialog',
    '@radix-ui/react-checkbox',
    '@radix-ui/react-collapsible',
    '@radix-ui/react-dialog',
    '@radix-ui/react-dropdown-menu',
    '@radix-ui/react-hover-card',
    '@radix-ui/react-label',
    '@radix-ui/react-menubar',
    '@radix-ui/react-navigation-menu',
    '@radix-ui/react-popover',
    '@radix-ui/react-progress',
    '@radix-ui/react-radio-group',
    '@radix-ui/react-scroll-area',
    '@radix-ui/react-select',
    '@radix-ui/react-separator',
    '@radix-ui/react-slider',
    '@radix-ui/react-slot',
    '@radix-ui/react-switch',
    '@radix-ui/react-tabs',
    '@radix-ui/react-toggle',
    '@radix-ui/react-toggle-group',
    '@radix-ui/react-tooltip',
  ],
},
```

This deliberately moves `clsx`, `tailwind-merge`, and `class-variance-authority` out of whatever route/vendor chunk Rollup chooses. Without this, the tiny `cn()` utility can accidentally import a chart vendor chunk.

- [ ] **Step 2: Run budget test**

Run:

```powershell
cd frontend
npm run test:perf-budget
```

Expected: still FAIL if `StatisticsPage`, `BigSnapshotPage`, `Screener`, or `MarketPage` statically imports chart-heavy code. The combined `vendor-charts-*` failure should be gone.

- [ ] **Step 3: Commit vendor split**

```powershell
git add frontend/vite.config.ts
git commit -m "perf: split chart and ui utility vendor chunks"
```

---

### Task 10: Lazy-Load Statistics Chart Tabs

**Files:**
- Modify: `frontend/src/pages/StatisticsPage.tsx`

- [ ] **Step 1: Convert static statistics tab imports to lazy imports**

Replace:

```tsx
import MicrostructureTab from '../components/statistics/MicrostructureTab'
import MoneyFlowTab from '../components/statistics/MoneyFlowTab'
import DerivativesTab from '../components/statistics/DerivativesTab'

const FootprintTab = lazy(() => import('../components/statistics/FootprintTab'))
const FactorICTab = lazy(() => import('../components/statistics/FactorICTab'))
```

with:

```tsx
const MicrostructureTab = lazy(() => import('../components/statistics/MicrostructureTab'))
const MoneyFlowTab = lazy(() => import('../components/statistics/MoneyFlowTab'))
const DerivativesTab = lazy(() => import('../components/statistics/DerivativesTab'))
const FootprintTab = lazy(() => import('../components/statistics/FootprintTab'))
const FactorICTab = lazy(() => import('../components/statistics/FactorICTab'))
```

- [ ] **Step 2: Wrap all tab bodies in one Suspense boundary**

Replace the current tab body block:

```tsx
<div className="flex-1 overflow-hidden">
    {activeTab === 'microstructure' && <MicrostructureTab />}
    {activeTab === 'moneyflow' && <MoneyFlowTab />}
    {activeTab === 'derivatives' && <DerivativesTab />}
    {activeTab === 'footprint' && (
        <Suspense fallback={<div className="flex h-full items-center justify-center text-xs text-[#888]">Loading Footprint...</div>}>
            <FootprintTab />
        </Suspense>
    )}
    {activeTab === 'factoric' && (
        <Suspense fallback={<div className="flex h-full items-center justify-center text-xs text-[#888]">Loading Factor IC...</div>}>
            <FactorICTab />
        </Suspense>
    )}
</div>
```

with:

```tsx
<div className="flex-1 overflow-hidden">
    <Suspense fallback={<div className="flex h-full items-center justify-center text-xs text-[#888]">Loading...</div>}>
        {activeTab === 'microstructure' && <MicrostructureTab />}
        {activeTab === 'moneyflow' && <MoneyFlowTab />}
        {activeTab === 'derivatives' && <DerivativesTab />}
        {activeTab === 'footprint' && <FootprintTab />}
        {activeTab === 'factoric' && <FactorICTab />}
    </Suspense>
</div>
```

- [ ] **Step 3: Run build and budget check**

Run:

```powershell
cd frontend
npm run test:perf-budget
```

Expected: `StatisticsPage-*` may still reference dynamic dependencies for lazy tabs, but `/market` and `/screener` must not directly import chart vendor chunks.

- [ ] **Step 4: Commit statistics lazy loading**

```powershell
git add frontend/src/pages/StatisticsPage.tsx
git commit -m "perf: lazy-load statistics chart tabs"
```

---

### Task 11: Lazy-Load Chart-Heavy Big Snapshot Sections

**Files:**
- Modify: `frontend/src/pages/BigSnapshotPage.tsx`

- [ ] **Step 1: Convert chart-heavy snapshot imports to lazy imports**

At the top of `frontend/src/pages/BigSnapshotPage.tsx`, ensure React imports include `lazy` and `Suspense`:

```tsx
import { lazy, Suspense, useMemo } from 'react'
```

Replace static imports for Recharts-backed snapshot blocks:

```tsx
import { MarketWatchBlock } from '../components/snapshot/MarketWatchBlock'
import { LiquidityValuationBlock } from '../components/snapshot/LiquidityValuationBlock'
```

with:

```tsx
const MarketWatchBlock = lazy(() =>
    import('../components/snapshot/MarketWatchBlock').then((mod) => ({ default: mod.MarketWatchBlock })),
)
const LiquidityValuationBlock = lazy(() =>
    import('../components/snapshot/LiquidityValuationBlock').then((mod) => ({ default: mod.LiquidityValuationBlock })),
)
```

- [ ] **Step 2: Wrap each lazy block where it renders**

When rendering `MarketWatchBlock`, use:

```tsx
<Suspense fallback={<div className="h-48 border border-[#2a2a2a] bg-[#121414]" />}>
    <MarketWatchBlock data={data.market_watch} lang={language} />
</Suspense>
```

When rendering `LiquidityValuationBlock`, use:

```tsx
<Suspense fallback={<div className="h-80 border border-[#2a2a2a] bg-[#121414]" />}>
    <LiquidityValuationBlock liquidity={data.liquidity} valuation={data.valuation} lang={language} />
</Suspense>
```

Keep non-chart snapshot tables/cards statically imported so the page can paint useful content quickly.

- [ ] **Step 3: Run budget check**

Run:

```powershell
cd frontend
npm run test:perf-budget
```

Expected: PASS for the `MarketPage` and `Screener` chart-vendor isolation assertions. If the main index gzip budget still fails, complete Task 12 before tightening the final budget.

- [ ] **Step 4: Commit snapshot lazy sections**

```powershell
git add frontend/src/pages/BigSnapshotPage.tsx
git commit -m "perf: lazy-load chart-heavy snapshot sections"
```

---

### Task 12: Prepare Lazy Translation Loading Infrastructure

**Files:**
- Create: `frontend/src/lib/i18n/loadLanguage.ts`
- Create: `frontend/src/lib/i18n/locales/en.ts`
- Create: `frontend/src/lib/i18n/locales/cn.ts`
- Create: `frontend/src/lib/i18n/locales/tw.ts`
- Modify: `frontend/src/lib/i18n/translations.ts`
- Modify: `frontend/src/lib/store/languageStore.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/tests/i18nSessionFeatures.test.ts`

- [ ] **Step 1: Add the language loader module**

Create `frontend/src/lib/i18n/loadLanguage.ts`:

```ts
import type { Language } from './translations'

export type FlatTranslations = Record<string, string>

const loaded: Partial<Record<Language, FlatTranslations>> = {}

export function getLoadedTranslations(language: Language): FlatTranslations | undefined {
    return loaded[language]
}

export function setLoadedTranslations(language: Language, dictionary: FlatTranslations) {
    loaded[language] = dictionary
}

export async function loadLanguage(language: Language): Promise<FlatTranslations> {
    const existing = getLoadedTranslations(language)
    if (existing) return existing

    if (language === 'vi') {
        const mod = await import('./translations')
        const dictionary = mod.exportLanguageDictionary('vi')
        setLoadedTranslations('vi', dictionary)
        return dictionary
    }

    const mod = await import(`./locales/${language}.ts`)
    const dictionary = mod.default as FlatTranslations
    setLoadedTranslations(language, dictionary)
    return dictionary
}
```

- [ ] **Step 2: Add locale dictionary modules**

Create `frontend/src/lib/i18n/locales/en.ts`:

```ts
import { exportLanguageDictionary } from '../translations'

export default exportLanguageDictionary('en')
```

Create `frontend/src/lib/i18n/locales/cn.ts`:

```ts
import { exportLanguageDictionary } from '../translations'

export default exportLanguageDictionary('cn')
```

Create `frontend/src/lib/i18n/locales/tw.ts`:

```ts
import { exportLanguageDictionary } from '../translations'

export default exportLanguageDictionary('tw')
```

This task introduces the loader interface and app rerender path needed for locale chunks. It is intentionally low-risk: runtime behavior remains compatible while follow-up locale extraction can move `en`, `cn`, and `tw` data out of `translations.ts` without changing component call sites.

- [ ] **Step 3: Add dictionary export helper and loaded dictionary lookup**

In `frontend/src/lib/i18n/translations.ts`, add this helper after the `translations` object:

```ts
export function exportLanguageDictionary(language: Language): Record<string, string> {
    return Object.fromEntries(
        Object.entries(translations).map(([key, entry]) => [key, entry[language] || entry.vi || '']),
    )
}
```

Then update `t()` to check loaded flat dictionaries first:

```ts
export function t(key: string, language: Language): string {
    const loaded = getLoadedTranslations(language);
    const loadedValue = loaded?.[key];
    if (loadedValue) return loadedValue;

    const entry = translations[key];
    if (!entry) {
        if (!key.endsWith('.tip') && !key.endsWith('.tooltip')) {
            console.warn(`Missing translation key: ${key}`);
        }
        return '';
    }
    return entry[language] || entry.vi || '';
}
```

Also add this import at the top:

```ts
import { getLoadedTranslations } from './loadLanguage';
```

- [ ] **Step 4: Add revision state to `languageStore`**

In `frontend/src/lib/store/languageStore.ts`, add:

```ts
import { loadLanguage } from '../i18n/loadLanguage';
```

Extend `LanguageState`:

```ts
interface LanguageState {
    language: Language;
    translationRevision: number;
    isLanguageLoading: boolean;
    setLanguage: (lang: Language) => void;
    ensureLanguageLoaded: (lang?: Language) => Promise<void>;
}
```

Replace the store initializer with:

```ts
(set, get) => ({
    language: 'vi',
    translationRevision: 0,
    isLanguageLoading: false,
    setLanguage: (lang) => {
        set({ language: lang });
        void get().ensureLanguageLoaded(lang);
    },
    ensureLanguageLoaded: async (lang = get().language) => {
        set({ isLanguageLoading: true });
        try {
            await loadLanguage(lang);
            set((state) => ({
                translationRevision: state.translationRevision + 1,
                isLanguageLoading: false,
            }));
        } catch {
            set({ isLanguageLoading: false });
        }
    },
})
```

- [ ] **Step 5: Mount an i18n bootstrapper in `App.tsx`**

In `frontend/src/App.tsx`, import:

```tsx
import { useLanguageStore } from './lib/store/languageStore'
```

Add this component above `export default function App()`:

```tsx
function I18nBootstrapper({ children }: { children: React.ReactNode }) {
  const language = useLanguageStore((state) => state.language)
  const translationRevision = useLanguageStore((state) => state.translationRevision)
  const ensureLanguageLoaded = useLanguageStore((state) => state.ensureLanguageLoaded)

  useEffect(() => {
    void ensureLanguageLoaded(language)
  }, [ensureLanguageLoaded, language])

  void translationRevision
  return <>{children}</>
}
```

Wrap `TerminalLayout` with it:

```tsx
<I18nBootstrapper>
  <TerminalLayout>
    ...
  </TerminalLayout>
</I18nBootstrapper>
```

- [ ] **Step 6: Update i18n test to cover dictionary export**

In `frontend/tests/i18nSessionFeatures.test.ts`, update the import:

```ts
import { exportLanguageDictionary, translations, type Language } from '../src/lib/i18n/translations';
```

Add this after `const languages`:

```ts
for (const language of languages) {
    const dictionary = exportLanguageDictionary(language);
    assert.ok(Object.keys(dictionary).length > 100, `${language} dictionary should export many keys`);
    assert.equal(typeof dictionary['nav.market'], 'string');
}
```

- [ ] **Step 7: Run tests and budget check**

Run:

```powershell
cd frontend
npm run test
npm run test:perf-budget
```

Expected: tests PASS. This task should not make the main bundle larger than the budget in `performanceBudget.test.ts`; the larger i18n byte reduction comes when locale data is physically moved into standalone dictionaries using this loader contract.

- [ ] **Step 8: Commit i18n loading infrastructure**

```powershell
git add frontend/src/lib/i18n/loadLanguage.ts frontend/src/lib/i18n/locales/en.ts frontend/src/lib/i18n/locales/cn.ts frontend/src/lib/i18n/locales/tw.ts frontend/src/lib/i18n/translations.ts frontend/src/lib/store/languageStore.ts frontend/src/App.tsx frontend/tests/i18nSessionFeatures.test.ts
git commit -m "perf: add lazy translation loading infrastructure"
```

---

### Task 13: Replace Remaining CompanyDetail Raw Fetches With React Query

**Files:**
- Create: `frontend/src/lib/hooks/useCompanyDetail.ts`
- Create: `frontend/src/lib/hooks/useCompanyOwnership.ts`
- Modify: `frontend/src/pages/CompanyDetail.tsx`

- [ ] **Step 1: Create `useCompanyDetail` hook**

Create `frontend/src/lib/hooks/useCompanyDetail.ts`:

```ts
import { useQuery } from '@tanstack/react-query'
import { buildApiUrl } from '../api/base'

export interface CompanyDetailData {
    ticker: string
    name: string
    name_en?: string | null
    name_cn?: string | null
    name_tw?: string | null
    names?: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null } | null
    exchange: string
    icb_level1?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null
    icb_level2?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null
    icb_level3?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null
    icb_level4?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null
    description: string
    history: string
    website: string
    marketCap: number
    pe: number
    pb: number
    roe: number
    roa: number
    eps: number
    bvps: number
    beta: number
    totalVolume: number
    avgVolume30d: number
    high52w: number
    low52w: number
    foreignRoom: number
    foreignBuy: number
    foreignSell: number
    foreignOwnershipPct: number
    cashDividend: number
    dividendYield: number
    currentPrice: number
    priceChange: number
    priceChangePercent: number
}

function normalizeCompany(data: any): CompanyDetailData {
    return {
        ticker: data.ticker,
        name: data.name || data.ticker,
        name_en: data.name_en || null,
        name_cn: data.name_cn || null,
        name_tw: data.name_tw || null,
        names: data.names || null,
        exchange: data.exchange || '-',
        icb_level1: data.icb_level1 || null,
        icb_level2: data.icb_level2 || null,
        icb_level3: data.icb_level3 || null,
        icb_level4: data.icb_level4 || null,
        description: data.description || '',
        history: data.history || '',
        website: data.website || '',
        marketCap: parseFloat(data.market_cap) || 0,
        pe: parseFloat(data.pe_ratio) || 0,
        pb: parseFloat(data.pb_ratio) || 0,
        roe: parseFloat(data.roe) || 0,
        roa: parseFloat(data.roa) || 0,
        eps: parseFloat(data.eps) || 0,
        bvps: parseFloat(data.bvps) || 0,
        beta: parseFloat(data.beta) || 0,
        totalVolume: parseInt(data.total_volume) || 0,
        avgVolume30d: parseInt(data.avg_volume_30d) || 0,
        high52w: parseFloat(data.high_52w) || 0,
        low52w: parseFloat(data.low_52w) || 0,
        foreignRoom: parseInt(data.foreign_room) || 0,
        foreignBuy: parseInt(data.foreign_buy) || 0,
        foreignSell: parseInt(data.foreign_sell) || 0,
        foreignOwnershipPct: parseFloat(data.foreign_ownership_pct) || 0,
        cashDividend: parseFloat(data.cash_dividend) || 0,
        dividendYield: parseFloat(data.dividend_yield) || 0,
        currentPrice: parseFloat(data.last_price) || 0,
        priceChange: parseFloat(data.change_1d) || 0,
        priceChangePercent: parseFloat(data.change_1d) || 0,
    }
}

async function fetchCompanyDetail(ticker: string): Promise<CompanyDetailData> {
    const response = await fetch(buildApiUrl(`/companies/${ticker}/`))
    if (!response.ok) throw new Error(`API error: ${response.status}`)
    return normalizeCompany(await response.json())
}

export function useCompanyDetail(ticker: string) {
    return useQuery({
        queryKey: ['company-detail', ticker],
        queryFn: () => fetchCompanyDetail(ticker),
        enabled: !!ticker,
        staleTime: 30 * 60 * 1000,
    })
}
```

- [ ] **Step 2: Create `useCompanyOwnership` hook**

Create `frontend/src/lib/hooks/useCompanyOwnership.ts`:

```ts
import { useQuery } from '@tanstack/react-query'
import { buildApiUrl } from '../api/base'

export interface OwnershipSlice {
    name: string
    value: number
}

async function fetchCompanyOwnership(ticker: string): Promise<OwnershipSlice[]> {
    const response = await fetch(buildApiUrl(`/companies/${ticker}/ownership-data/`))
    if (!response.ok) throw new Error(`API error: ${response.status}`)
    return response.json()
}

export function useCompanyOwnership(ticker: string, enabled: boolean) {
    return useQuery({
        queryKey: ['company-ownership', ticker],
        queryFn: () => fetchCompanyOwnership(ticker),
        enabled: !!ticker && enabled,
        staleTime: 6 * 60 * 60 * 1000,
    })
}
```

- [ ] **Step 3: Replace CompanyDetail company fetch**

In `frontend/src/pages/CompanyDetail.tsx`, import:

```tsx
import { useCompanyDetail } from '../lib/hooks/useCompanyDetail'
import { useCompanyOwnership } from '../lib/hooks/useCompanyOwnership'
import { useHealthScore } from '../lib/hooks/useHealthScore'
```

Inside `CompanyDetail`, replace the local `company` and `isLoading` state with:

```tsx
const { data: company, isLoading } = useCompanyDetail(effectiveTicker)
```

Delete the `useEffect` that fetches `/companies/${effectiveTicker}/`.

- [ ] **Step 4: Replace ownership fetch**

Replace the local ownership fetch effect with:

```tsx
const { data: ownershipData = [] } = useCompanyOwnership(effectiveTicker, activeTab === 'profile')
```

Delete the `useEffect` that fetches `/companies/${effectiveTicker}/ownership-data/`.

- [ ] **Step 5: Replace health score fetches**

Replace the `availableHealthPeriods`, `healthScoreData`, and `healthScoreLoading` state/effects with:

```tsx
const {
    data: healthScoreData,
    isLoading: healthScoreLoading,
    availablePeriods: availableHealthPeriods,
} = useHealthScore({
    ticker: effectiveTicker,
    periodType: healthPeriodType,
    year: healthYear,
    period: healthPeriod,
    enabled: activeTab === 'health',
})
```

Delete the two `useEffect` blocks that fetch `health-score-periods` and `health-score`.

- [ ] **Step 6: Run tests and company route smoke**

Run:

```powershell
cd frontend
npm run test
npx vite build
```

Then run the dev server and check:

```powershell
npm run dev -- --host 127.0.0.1 --port 5173
```

Open:

```text
http://127.0.0.1:5173/stocks/FPT
```

Expected: company header, chart tab, health tab, and profile tab still render. Navigating away and back should reuse React Query cache.

- [ ] **Step 7: Commit React Query company cleanup**

```powershell
git add frontend/src/lib/hooks/useCompanyDetail.ts frontend/src/lib/hooks/useCompanyOwnership.ts frontend/src/pages/CompanyDetail.tsx
git commit -m "perf: cache CompanyDetail data with React Query"
```

---

### Task 14: Lazy-Load CompanyDetail Non-Initial Tabs

**Files:**
- Create: `frontend/src/components/company/tabs/CompanyFinancialsPanel.tsx`
- Create: `frontend/src/components/company/tabs/CompanyHealthPanel.tsx`
- Create: `frontend/src/components/company/tabs/CompanyProfilePanel.tsx`
- Modify: `frontend/src/pages/CompanyDetail.tsx`

- [ ] **Step 1: Extract financials tab panel**

Create `frontend/src/components/company/tabs/CompanyFinancialsPanel.tsx` with props that accept already-loaded report data and UI state:

```tsx
import { FinancialReportTable, BCTTSummaryTable } from '../FinancialReportTable'
import type { FinancialReport, ReportType } from '../../../lib/hooks/useFinancialReports'

interface Props {
    reportType: ReportType
    setReportType: (type: ReportType) => void
    reports: FinancialReport[]
    bcttGroups: { KQKD: FinancialReport[]; CDKT: FinancialReport[]; CSTC: FinancialReport[] }
    reportsLoading: boolean
    unitLabel: string
}

export function CompanyFinancialsPanel({
    reportType,
    setReportType,
    reports,
    bcttGroups,
    reportsLoading,
    unitLabel,
}: Props) {
    return (
        <div>
            <div className="mb-6 flex flex-wrap gap-1.5">
                {(['BCTT', 'CDKT', 'KQKD', 'LCTT', 'CSTC', 'CTKH'] as ReportType[]).map((type) => (
                    <button
                        key={type}
                        onClick={() => setReportType(type)}
                        className={`px-2 py-1.5 text-xs font-medium border ${reportType === type ? 'border-[#ffb800] text-[#ffb800]' : 'border-[#2a2a2a] text-[#d5c4ab]'}`}
                    >
                        {type}
                    </button>
                ))}
            </div>
            {reportType === 'BCTT' ? (
                <BCTTSummaryTable reportGroups={bcttGroups} isLoading={reportsLoading} unitLabel={unitLabel} />
            ) : (
                <FinancialReportTable reports={reports} isLoading={reportsLoading} unitLabel={unitLabel} />
            )}
        </div>
    )
}
```

After this compiles, move the richer existing financial tab markup from `CompanyDetail.tsx` into this component while preserving the same props. Keep the simple version above as the fallback implementation during extraction.

- [ ] **Step 2: Extract health panel**

Create `frontend/src/components/company/tabs/CompanyHealthPanel.tsx`:

```tsx
import { HealthScoreCard, type HealthScoreData } from '../HealthScoreCard'

interface AvailablePeriod {
    year: number
    period: string
}

interface Props {
    data: HealthScoreData | null
    isLoading: boolean
    availablePeriods: AvailablePeriod[]
}

export function CompanyHealthPanel({ data, isLoading, availablePeriods }: Props) {
    if (isLoading) {
        return <div className="h-64 flex items-center justify-center text-sm text-muted-foreground">Loading health score...</div>
    }

    if (!data) {
        return <div className="h-64 flex items-center justify-center text-sm text-muted-foreground">No health score data</div>
    }

    return (
        <div className="space-y-3">
            <div className="text-xs text-muted-foreground">Available periods: {availablePeriods.length}</div>
            <HealthScoreCard data={data} />
        </div>
    )
}
```

If `HealthScoreCard` currently requires additional props, copy the exact props from the existing `CompanyDetail.tsx` usage and add them to this component's `Props` interface before running tests.

- [ ] **Step 3: Extract profile panel**

Create `frontend/src/components/company/tabs/CompanyProfilePanel.tsx`:

```tsx
import { OwnershipPieChart } from '../OwnershipPieChart'
import type { CompanyDetailData } from '../../../lib/hooks/useCompanyDetail'
import type { OwnershipSlice } from '../../../lib/hooks/useCompanyOwnership'

interface Props {
    company: CompanyDetailData
    ownershipData: OwnershipSlice[]
}

export function CompanyProfilePanel({ company, ownershipData }: Props) {
    return (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
            <section className="border border-[#2a2a2a] bg-[#111111] p-4">
                <h2 className="text-lg font-semibold text-foreground">{company.name}</h2>
                {company.website && (
                    <a className="mt-2 block text-sm text-[#ffb800]" href={company.website} target="_blank" rel="noreferrer">
                        {company.website}
                    </a>
                )}
                <p className="mt-3 text-sm text-muted-foreground whitespace-pre-line">{company.description || company.history || '-'}</p>
            </section>
            <section className="border border-[#2a2a2a] bg-[#111111] p-4">
                <OwnershipPieChart data={ownershipData} />
            </section>
        </div>
    )
}
```

If `OwnershipPieChart` currently uses a different prop name, mirror the existing `CompanyDetail.tsx` usage exactly.

- [ ] **Step 4: Lazy import the new panels in `CompanyDetail.tsx`**

Add:

```tsx
import { lazy, Suspense, useState, useEffect, useMemo, useCallback } from 'react';
```

Replace static imports for the extracted panels with:

```tsx
const CompanyFinancialsPanel = lazy(() =>
    import('../components/company/tabs/CompanyFinancialsPanel').then((mod) => ({ default: mod.CompanyFinancialsPanel })),
)
const CompanyHealthPanel = lazy(() =>
    import('../components/company/tabs/CompanyHealthPanel').then((mod) => ({ default: mod.CompanyHealthPanel })),
)
const CompanyProfilePanel = lazy(() =>
    import('../components/company/tabs/CompanyProfilePanel').then((mod) => ({ default: mod.CompanyProfilePanel })),
)
```

Render these inside Suspense only when their tab is active:

```tsx
{activeTab === 'financials' && (
    <Suspense fallback={<div className="h-64 flex items-center justify-center text-sm text-muted-foreground">Loading financials...</div>}>
        <CompanyFinancialsPanel
            reportType={reportType}
            setReportType={setReportType}
            reports={processedReports}
            bcttGroups={processedBCTT}
            reportsLoading={reportsLoading}
            unitLabel={tableUnitLabel}
        />
    </Suspense>
)}
```

Use the same pattern for `health` and `profile`.

- [ ] **Step 5: Run route and budget checks**

Run:

```powershell
cd frontend
npm run test
npm run test:perf-budget
```

Expected: tests PASS. `CompanyDetail-*` raw chunk size should shrink because health/profile/financials code moved behind lazy panel chunks. If `CompanyDetail-*` remains above 120 KiB raw, inspect its imports with:

```powershell
Get-Content -LiteralPath (Get-ChildItem dist/assets/CompanyDetail-*.js | Select-Object -First 1).FullName -TotalCount 1
```

- [ ] **Step 6: Commit CompanyDetail tab splitting**

```powershell
git add frontend/src/components/company/tabs/CompanyFinancialsPanel.tsx frontend/src/components/company/tabs/CompanyHealthPanel.tsx frontend/src/components/company/tabs/CompanyProfilePanel.tsx frontend/src/pages/CompanyDetail.tsx
git commit -m "perf: lazy-load CompanyDetail secondary tabs"
```

---

### Task 15: Final Performance Verification

**Files:**
- No source edits expected.

- [ ] **Step 1: Run all automated frontend checks**

Run:

```powershell
cd frontend
npm run test
npm run test:perf-budget
npm run build
```

Expected: all commands PASS.

- [ ] **Step 2: Capture final bundle summary**

Run:

```powershell
cd frontend
npx vite build
Get-ChildItem -LiteralPath dist\assets -Filter *.js | Sort-Object Length -Descending | Select-Object -First 12 Name,Length
```

Expected:
- No `vendor-charts-*` combined chunk.
- `vendor-recharts-*` and `vendor-lightweight-charts-*` exist separately.
- `MarketPage-*` and `Screener-*` do not import either chart vendor chunk.
- `index-*` gzip is at or below the budget in `performanceBudget.test.ts`.

- [ ] **Step 3: Manual user-flow smoke**

Run:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open and verify:

```text
http://127.0.0.1:5173/market
http://127.0.0.1:5173/screener
http://127.0.0.1:5173/statistics
http://127.0.0.1:5173/snapshot
http://127.0.0.1:5173/stocks/FPT
```

Expected:
- `/market` paints without auth-blocking spinner.
- `/screener` table works and column/filter interactions still work.
- `/statistics` loads only the selected tab and can switch all tabs.
- `/snapshot` renders tables first and chart-heavy blocks fill in through Suspense.
- `/stocks/FPT` chart renders first; secondary tabs load only when selected.

- [ ] **Step 4: Commit final verification notes if needed**

If you record final bundle metrics in a doc, create `docs/performance/2026-06-18-frontend-bundle-results.md` with:

```md
# Frontend Bundle Results - 2026-06-18

## Checks

- `npm run test`: PASS
- `npm run test:perf-budget`: PASS
- `npm run build`: PASS

## Bundle Outcomes

- Combined `vendor-charts-*`: removed
- `vendor-recharts-*`: present
- `vendor-lightweight-charts-*`: present
- `/market` direct chart vendor dependency: none
- `/screener` direct chart vendor dependency: none
```

Commit it:

```powershell
git add docs/performance/2026-06-18-frontend-bundle-results.md
git commit -m "docs: record frontend performance verification"
```

---

## Rollback Plan

If the background bootstrap causes unexpected auth behavior, revert the commits from Tasks 2 through 5 in reverse order. The app will return to the previous full-screen `AuthInit` gate because Task 2 is the architectural switch. Keep the Task 1 regression test reverted as well if rolling back that feature, because it intentionally fails against the old behavior.

If vendor splitting causes a production-only loading error, revert Tasks 9 through 11 together. Those tasks are coupled by the `performanceBudget.test.ts` expectations.

If CompanyDetail tab extraction causes a behavioral regression, revert Task 14 first. Task 13 can remain independently useful because React Query company data caching preserves the same visible UI contract.

---

## Success Criteria

- Public routes are no longer blocked by `refreshToken()` or `fetchMe()`.
- Protected routes still prevent unauthenticated access.
- Valid refresh-cookie sessions hydrate `user` and watchlist in the background.
- The header does not flash a sign-in button while auth bootstrap is still running.
- Login and 2FA return users to the protected route they originally requested.
- `frontend/tests/authBootstrapNonBlocking.test.ts` prevents reintroducing the full-app auth gate.
- `npm run build` passes after the current TypeScript blockers are fixed.
- `npm run test:perf-budget` passes and prevents recreating a combined `vendor-charts-*` chunk.
- Initial HTML does not preload `vendor-recharts-*`, `vendor-lightweight-charts-*`, or `CompanyDetail-*`.
- `/market` and `/screener` route chunks do not directly import Recharts or Lightweight Charts.
- Statistics and Big Snapshot chart-heavy sections load behind route/tab-level Suspense instead of being forced into every public route.
- CompanyDetail caches company, ownership, and health-score data through React Query, and secondary tabs load only when selected.
