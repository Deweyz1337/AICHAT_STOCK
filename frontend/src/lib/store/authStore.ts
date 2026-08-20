import { create } from 'zustand'
import { apiClient } from '../api/client'
import type { AiModelAccess } from '../api/aiAnalysis'

interface User {
    id: number
    email: string
    username: string
    first_name: string
    last_name: string
    phone_number: string
    avatar_url: string | null
    admin_url: string | null
    preferred_language: string
    preferred_currency: string
    is_2fa_enabled: boolean
    is_sms_enabled: boolean
    is_staff: boolean
    is_superuser: boolean
    email_verified_at: string | null
    ai_model_access: AiModelAccess
    date_joined: string
}

interface AuthState {
    user: User | null
    accessToken: string | null
    isAuthenticated: boolean
    isLoading: boolean

    login: (login: string, password: string, rememberMe?: boolean) => Promise<void>
    register: (email: string, username: string, password: string, passwordConfirm: string) => Promise<void>
    logout: () => Promise<void>
    refreshToken: () => Promise<string | null>
    fetchMe: () => Promise<void>
    setAccessToken: (token: string | null) => void
    setAuth: (accessToken: string, user: User) => void
    clearAuth: () => void
}

export const useAuthStore = create<AuthState>()((set, get) => ({
    user: null,
    accessToken: null,
    isAuthenticated: false,
    isLoading: true,

    setAccessToken: (token) => set({ accessToken: token }),

    clearAuth: () => set({
        user: null,
        accessToken: null,
        isAuthenticated: false,
        isLoading: false,
    }),

    setAuth: (accessToken, user) => set({
        accessToken,
        user,
        isAuthenticated: true,
        isLoading: false,
    }),

    login: async (login, password, rememberMe = false) => {
        const res = await apiClient.post('/auth/login/', {
            login,
            password,
            remember_me: rememberMe,
        })

        // 2FA required — throw special error for Login page to handle
        if (res.data.requires_2fa) {
            const err = new Error('2FA_REQUIRED') as Error & { requires_2fa: boolean; temp_token: string; email: string }
            err.requires_2fa = true
            err.temp_token = res.data.temp_token
            err.email = res.data.email
            throw err
        }

        set({
            accessToken: res.data.access,
            user: res.data.user,
            isAuthenticated: true,
            isLoading: false,
        })
    },

    register: async (email, username, password, passwordConfirm) => {
        await apiClient.post('/auth/register/', {
            email,
            username,
            password,
            password_confirm: passwordConfirm,
        })
    },

    logout: async () => {
        try {
            await apiClient.post('/auth/logout/')
        } catch {
            // Ignore errors — clear local state regardless
        }
        get().clearAuth()
    },

    refreshToken: async () => {
        try {
            const res = await apiClient.post('/auth/refresh/')
            const token = res.data.access
            set({ accessToken: token })
            return token
        } catch {
            get().clearAuth()
            return null
        }
    },

    fetchMe: async () => {
        try {
            const res = await apiClient.get('/auth/me/')
            set({ user: res.data, isAuthenticated: true, isLoading: false })
        } catch {
            get().clearAuth()
        }
    },
}))
