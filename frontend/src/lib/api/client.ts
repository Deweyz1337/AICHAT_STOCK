import axios from 'axios'
import { useAuthStore } from '../store/authStore'
import { API_BASE_URL } from './base'

export const apiClient = axios.create({
    baseURL: API_BASE_URL,
    headers: { 'Content-Type': 'application/json' },
    withCredentials: true, // Send httpOnly cookies (refresh_token)
})

let apiSessionBootstrapPromise: Promise<void> | null = null

async function ensureApiSession(): Promise<void> {
    if (!apiSessionBootstrapPromise) {
        apiSessionBootstrapPromise = fetch(`${API_BASE_URL}/core/health/`, {
            credentials: 'include',
            headers: { Accept: 'application/json' },
        })
            .then((response) => {
                if (!response.ok) {
                    throw new Error('API session bootstrap failed')
                }
            })
            .finally(() => {
                apiSessionBootstrapPromise = null
            })
    }

    return apiSessionBootstrapPromise
}

// Attach Bearer token to every request
apiClient.interceptors.request.use((config) => {
    const token = useAuthStore.getState().accessToken
    const isAuthEndpoint = config.url?.includes('/auth/login')
        || config.url?.includes('/auth/register')
        || config.url?.includes('/auth/refresh')
    if (token && !isAuthEndpoint) {
        config.headers.Authorization = `Bearer ${token}`
    }

    // Attach language header
    const language = localStorage.getItem('language-storage')
    if (language) {
        try {
            const parsed = JSON.parse(language)
            const langCode = parsed?.state?.language
            let acceptLang = 'vi'
            if (langCode === 'cn') acceptLang = 'zh-hans'
            else if (langCode === 'tw') acceptLang = 'zh-hant'

            config.headers['Accept-Language'] = acceptLang
        } catch {
            config.headers['Accept-Language'] = 'vi'
        }
    }

    return config
})

// Handle 401 — attempt refresh then retry
let isRefreshing = false
let failedQueue: Array<{
    resolve: (token: string) => void
    reject: (err: unknown) => void
}> = []

function processQueue(error: unknown, token: string | null) {
    failedQueue.forEach(({ resolve, reject }) => {
        if (error) { reject(error) } else { resolve(token!) }
    })
    failedQueue = []
}

apiClient.interceptors.response.use(
    (response) => response,
    async (error) => {
        const originalRequest = error.config

        // Skip refresh for auth endpoints (avoid infinite loop)
        const isAuthEndpoint = originalRequest.url?.includes('/auth/login')
            || originalRequest.url?.includes('/auth/register')
            || originalRequest.url?.includes('/auth/refresh')

        const needsApiSession = error.response?.status === 403
            && error.response?.data?.error?.code === 'api_session_required'

        if (needsApiSession && !originalRequest._apiSessionRetry) {
            originalRequest._apiSessionRetry = true
            await ensureApiSession()
            return apiClient(originalRequest)
        }

        if (error.response?.status !== 401 || originalRequest._retry || isAuthEndpoint) {
            return Promise.reject(error)
        }

        if (isRefreshing) {
            return new Promise((resolve, reject) => {
                failedQueue.push({
                    resolve: (token: string) => {
                        originalRequest.headers.Authorization = `Bearer ${token}`
                        resolve(apiClient(originalRequest))
                    },
                    reject,
                })
            })
        }

        originalRequest._retry = true
        isRefreshing = true

        try {
            const newToken = await useAuthStore.getState().refreshToken()
            if (newToken) {
                processQueue(null, newToken)
                originalRequest.headers.Authorization = `Bearer ${newToken}`
                return apiClient(originalRequest)
            }
            processQueue(new Error('Refresh failed'), null)
            return Promise.reject(error)
        } catch (refreshError) {
            processQueue(refreshError, null)
            return Promise.reject(refreshError)
        } finally {
            isRefreshing = false
        }
    }
)
