import { create } from 'zustand'

interface UIStore {
    theme: 'light' | 'dark'
    sidebarOpen: boolean
    density: 'compact' | 'normal'
    toggleTheme: () => void
    toggleSidebar: () => void
    setDensity: (d: 'compact' | 'normal') => void
}

export const useUIStore = create<UIStore>((set) => ({
    theme: 'dark',
    sidebarOpen: true,
    density: 'compact',
    toggleTheme: () => set((s) => {
        const newTheme = s.theme === 'light' ? 'dark' : 'light'
        document.documentElement.classList.toggle('dark', newTheme === 'dark')
        localStorage.setItem('tradingweb-theme', newTheme)
        return { theme: newTheme }
    }),
    toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
    setDensity: (density) => set({ density }),
}))

// Initialize theme on load
if (typeof window !== 'undefined') {
    const saved = localStorage.getItem('tradingweb-theme')
    const theme = saved === 'light' || saved === 'dark' ? saved : 'dark'
    document.documentElement.classList.toggle('dark', theme === 'dark')
    useUIStore.setState({ theme })
}
