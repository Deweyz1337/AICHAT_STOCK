import { lazy, Suspense, useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate, useParams } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from './lib/store/authStore'
import { useWatchlistStore } from './lib/store/watchlistStore'
import TerminalLayout from './components/layout/TerminalLayout'
import ProtectedRoute from './components/auth/ProtectedRoute'
import './index.css'

const Screener = lazy(() => import('./pages/Screener'))
const CompanyDetail = lazy(() => import('./pages/CompanyDetail'))
const AiToolsPage = lazy(() => import('./pages/AiToolsPage'))
const MarketPage = lazy(() => import('./pages/MarketPage'))
const StatisticsPage = lazy(() => import('./pages/StatisticsPage'))
const MacroPage = lazy(() => import('./pages/MacroPage'))
const PolicyPage = lazy(() => import('./pages/PolicyPage'))
const BigSnapshotPage = lazy(() => import('./pages/BigSnapshotPage'))
const AboutMePage = lazy(() => import('./pages/AboutMePage'))
const Login = lazy(() => import('./pages/Login'))
const Register = lazy(() => import('./pages/Register'))
const Profile = lazy(() => import('./pages/Profile'))
const ForgotPassword = lazy(() => import('./pages/ForgotPassword'))
const ChangePassword = lazy(() => import('./pages/ChangePassword'))

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60 * 1000,      // 5 minutes — most data is EOD
      gcTime: 30 * 60 * 1000,         // keep unused data 30 min before GC
      refetchOnWindowFocus: false,     // don't refetch on alt-tab
      refetchOnReconnect: false,       // don't refetch on network reconnect
      retry: 1,                        // single retry on failure
    },
  },
})
let authBootstrapPromise: Promise<void> | null = null

function initializeAuthSession(): Promise<void> {
  if (!authBootstrapPromise) {
    authBootstrapPromise = (async () => {
      const { refreshToken, fetchMe } = useAuthStore.getState()
      const token = await refreshToken()
      if (token) {
        await fetchMe()
        useWatchlistStore.getState().fetchWatchlist()
      } else {
        useAuthStore.setState({ isLoading: false })
      }
    })().finally(() => {
      authBootstrapPromise = null
    })
  }

  return authBootstrapPromise
}

function AuthInit({ children }: { children: React.ReactNode }) {
  const isLoading = useAuthStore(state => state.isLoading)

  useEffect(() => {
    initializeAuthSession()
  }, [])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-app-dvh bg-background">
        <div className="flex flex-col items-center gap-3">
          <div className="animate-spin h-8 w-8 border-2 border-primary border-t-transparent rounded-full" />
          <p className="text-sm text-muted-foreground">Loading...</p>
        </div>
      </div>
    )
  }

  return <>{children}</>
}

function LegacyAiTickerRedirect() {
  const { ticker = '' } = useParams<{ ticker: string }>()
  return <Navigate to={`/ai/trading-agents/${encodeURIComponent(ticker.toUpperCase())}`} replace />
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthInit>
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
                <Route path="/ai" element={<AiToolsPage initialPanel="chatbot" />} />
                <Route path="/ai/trading-agents" element={<AiToolsPage initialPanel="trading_agents" />} />
                <Route path="/ai/trading-agents/:ticker" element={<AiToolsPage initialPanel="trading_agents" />} />
                <Route path="/ai/:ticker" element={<LegacyAiTickerRedirect />} />
                <Route path="/statistics" element={<StatisticsPage />} />
                <Route path="/macro" element={<MacroPage />} />
                <Route path="/policy" element={<PolicyPage />} />
                <Route path="/snapshot" element={<BigSnapshotPage />} />
                <Route path="/about" element={<AboutMePage />} />
                <Route path="/login" element={<Login />} />
                <Route path="/register" element={<Register />} />
                <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
                <Route path="/forgot-password" element={<ForgotPassword />} />
                <Route path="/change-password" element={<ProtectedRoute><ChangePassword /></ProtectedRoute>} />
              </Routes>
            </Suspense>
          </TerminalLayout>
        </AuthInit>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
