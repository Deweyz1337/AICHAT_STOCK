# Performance Optimization Design Spec

## Goal

Giảm initial page load time (bundle splitting) và API response latency (Redis caching) cho TRADINGWEB mà không thay đổi tính năng hiện có.

## Current State

### Frontend
- **Bundle**: 1,365 kB single chunk (gzip 413 kB) — tất cả pages + vendors trong 1 file
- **Code splitting**: Chỉ FootprintTab được lazy load
- **Data fetching**: 4/7 hooks tự quản lý state (useState/useEffect), không dùng React Query → mất cache, dedup, background refetch
- **React Query config**: Không có global defaults, `staleTime` quá ngắn (10s cho stocks)

### Backend
- **Caching**: Không có (mỗi request → raw SQL query qua SSH tunnel)
- **Có sẵn**: GZip middleware, CONN_MAX_AGE=600s, statement_timeout 10s

## Design

### Part 1: Frontend Code Splitting & React Query Optimization

#### 1A. Route-level Lazy Loading

Chuyển tất cả page imports trong `App.tsx` sang `React.lazy()`:

```tsx
const Screener = lazy(() => import('./pages/Screener'))
const CompanyDetail = lazy(() => import('./pages/CompanyDetail'))
const MarketPage = lazy(() => import('./pages/MarketPage'))
const StatisticsPage = lazy(() => import('./pages/StatisticsPage'))
const MacroPage = lazy(() => import('./pages/MacroPage'))
const PolicyPage = lazy(() => import('./pages/PolicyPage'))
const Login = lazy(() => import('./pages/Login'))
const Register = lazy(() => import('./pages/Register'))
const Profile = lazy(() => import('./pages/Profile'))
const ForgotPassword = lazy(() => import('./pages/ForgotPassword'))
const ChangePassword = lazy(() => import('./pages/ChangePassword'))
```

Wrap `<Routes>` với `<Suspense fallback={<LoadingSpinner />}>`.

#### 1B. Vite Manual Chunks

Tách vendor libraries thành chunks riêng (parallel download, long-term cache):

```ts
// vite.config.ts
build: {
  rollupOptions: {
    output: {
      manualChunks: {
        'vendor-react': ['react', 'react-dom', 'react-router-dom'],
        'vendor-charts': ['lightweight-charts', 'recharts'],
        'vendor-radix': [
          '@radix-ui/react-dialog',
          '@radix-ui/react-dropdown-menu',
          '@radix-ui/react-popover',
          '@radix-ui/react-select',
          '@radix-ui/react-tabs',
          '@radix-ui/react-tooltip',
          // ... other radix packages
        ],
        'vendor-query': ['@tanstack/react-query', 'zustand', 'axios'],
      },
    },
  },
}
```

**Expected result**: Initial load chỉ cần vendor-react + vendor-query + page chunk hiện tại. Charts/Radix load on-demand.

#### 1C. React Query Global Defaults

```tsx
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60 * 1000,      // 5 phút — data EOD không cần refetch liên tục
      gcTime: 30 * 60 * 1000,         // 30 phút cache trong memory
      refetchOnWindowFocus: false,     // Không refetch khi alt-tab
      retry: 1,                        // Chỉ retry 1 lần
    },
  },
})
```

#### 1D. Migrate Hooks sang React Query

Các hooks hiện tại dùng useState/useEffect thủ công → mất hết React Query benefits:

| Hook | Vấn đề | Sau khi migrate |
|------|---------|-----------------|
| `useDailyCandles` | Tự quản lý state, không cache | useQuery + queryKey per ticker/dateRange |
| `useHealthScore` | Tự quản lý state, 2 calls riêng lẻ | useQuery per ticker/period |
| `useFinancialReports` | Tự quản lý state | useQuery per ticker/type/term |
| `useIntradayStatistics` | Cần kiểm tra | Migrate nếu cùng pattern |

Benefits sau migrate:
- Automatic cache dedup (2 component cùng fetch 1 ticker → 1 request)
- Background refetch khi stale
- Optimistic cache sharing giữa pages
- DevTools để debug

### Part 2: Backend Redis Caching

#### 2A. Redis Infrastructure

- **VPS**: Redis 7+ chạy cùng server, bind 127.0.0.1:6379
- **Local dev**: Redis local (hoặc skip cache nếu Redis unavailable — graceful fallback)
- **Django package**: `django-redis` cho cache backend

#### 2B. Cache Strategy per Endpoint

| Endpoint | TTL | Key Pattern | Invalidation |
|----------|-----|-------------|--------------|
| `/api/v1/icb-level1/` ... `level5/` | 24h | `claw:icb:{level}:{parent}` | Manual hoặc daily cron |
| `/api/v1/stocks/overview/` | 30 phút | `claw:stocks:{params_hash}` | Time-based |
| `/api/v1/companies/<ticker>/` | 4h | `claw:company:{ticker}` | Time-based |
| `/api/v1/companies/<ticker>/daily-candles/` | 4h (trading hours), 12h (off-hours) | `claw:candles:{ticker}:{params_hash}` | Time-based |
| `/api/v1/companies/<ticker>/health-score/` | 6h | `claw:health:{ticker}:{period}` | Time-based |
| `/api/v1/financials/reports/` | 6h | `claw:fin:{ticker}:{type}:{params_hash}` | Time-based |
| `/api/v1/statistics/intraday/` | 30 phút | `claw:intraday:{params_hash}` | Time-based |
| `/api/v1/macro/heatmap/` | 4h | `claw:macro:{params_hash}` | Time-based |

#### 2C. Cache Layer Implementation

Decorator pattern cho views — không sửa logic queries:

```python
# backend/clawdata/cache.py
import hashlib
import json
from functools import wraps
from django.core.cache import cache

def cached_api(prefix: str, ttl: int, key_func=None):
    """Cache decorator for API views."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            # Build cache key
            if key_func:
                cache_key = f"claw:{prefix}:{key_func(*args, **kwargs)}"
            else:
                cache_key = f"claw:{prefix}"
            
            # Try cache
            cached = cache.get(cache_key)
            if cached is not None:
                return cached
            
            # Miss → execute query
            result = view_func(*args, **kwargs)
            cache.set(cache_key, result, ttl)
            return result
        return wrapper
    return decorator
```

#### 2D. Django Settings Addition

```python
# backend/config/settings.py
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0'),
        'OPTIONS': {
            'db': 0,
        },
        'KEY_PREFIX': 'tradingweb',
        'TIMEOUT': 300,  # 5 min default
    }
}
```

#### 2E. Graceful Fallback

Nếu Redis unavailable (local dev không cài Redis), cache operations silently fail → queries chạy trực tiếp như hiện tại. Không break existing behavior.

```python
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0'),
        'OPTIONS': {
            'ignore_exceptions': True,
        },
        ...
    }
}
```

## Expected Impact

| Metric | Before | After (estimated) |
|--------|--------|-------------------|
| Initial JS load | 1,365 kB | ~300-400 kB (page chunk + vendor-react + vendor-query) |
| FCP | ~2-3s | ~1-1.5s |
| API response (cached) | 50-200ms (DB query) | <5ms (Redis hit) |
| API response (cold) | 50-200ms | Same (Redis miss → normal query) |
| Subsequent navigation | Full re-render, no cache | Instant from React Query cache |

## Constraints

- **Không thay đổi tính năng** — chỉ performance layer
- **Không thay đổi API contract** — response format giữ nguyên
- **Backward compatible** — app hoạt động bình thường nếu Redis down
- **Hooks public interface giữ nguyên** — components không cần sửa

## Risks

- Manual chunks config cần update khi thêm Radix packages mới
- Redis memory usage cần monitor (recommend maxmemory 256MB + allkeys-lru)
- Cache stale data nếu VPS cập nhật data ngoài schedule → mitigate bằng TTL hợp lý

## Implementation Order

1. Frontend code splitting (App.tsx lazy + vite chunks) — impact lớn nhất, zero risk
2. React Query global config — quick win
3. Migrate hooks sang React Query — medium effort, high value
4. Redis setup + Django cache config — infrastructure
5. Add cache decorators to views — endpoint by endpoint, testable individually
