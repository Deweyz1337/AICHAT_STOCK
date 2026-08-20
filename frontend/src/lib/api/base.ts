const viteEnv = import.meta.env as { VITE_API_BASE_URL?: string } | undefined
const rawApiBaseUrl = viteEnv?.VITE_API_BASE_URL?.trim() || '/api/v1'

export const API_BASE_URL = rawApiBaseUrl.endsWith('/')
    ? rawApiBaseUrl.slice(0, -1)
    : rawApiBaseUrl

export function buildApiUrl(path: string): string {
    const normalizedPath = path.startsWith('/') ? path : `/${path}`
    return `${API_BASE_URL}${normalizedPath}`
}
