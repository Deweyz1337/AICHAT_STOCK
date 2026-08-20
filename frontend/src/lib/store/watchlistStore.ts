import { create } from 'zustand'
import { apiClient } from '../api/client'

interface WatchlistItem {
    id: number
    ticker: string
    added_at: string
}

interface WatchlistState {
    items: WatchlistItem[]
    tickers: Set<string>
    isLoaded: boolean

    fetchWatchlist: () => Promise<void>
    addTicker: (ticker: string) => Promise<void>
    removeTicker: (ticker: string) => Promise<void>
    toggleTicker: (ticker: string) => Promise<void>
    isWatchlisted: (ticker: string) => boolean
    clear: () => void
}

export const useWatchlistStore = create<WatchlistState>()((set, get) => ({
    items: [],
    tickers: new Set<string>(),
    isLoaded: false,

    fetchWatchlist: async () => {
        try {
            const res = await apiClient.get('/user/watchlist/')
            const items: WatchlistItem[] = res.data
            set({
                items,
                tickers: new Set(items.map((i) => i.ticker)),
                isLoaded: true,
            })
        } catch {
            set({ items: [], tickers: new Set(), isLoaded: true })
        }
    },

    addTicker: async (ticker: string) => {
        // Optimistic update
        set((state) => {
            const newTickers = new Set(state.tickers)
            newTickers.add(ticker)
            return { tickers: newTickers }
        })
        try {
            const res = await apiClient.post('/user/watchlist/', { ticker })
            set((state) => ({
                items: [...state.items, res.data],
            }))
        } catch {
            // Revert on failure
            set((state) => {
                const newTickers = new Set(state.tickers)
                newTickers.delete(ticker)
                return { tickers: newTickers }
            })
        }
    },

    removeTicker: async (ticker: string) => {
        // Optimistic update
        set((state) => {
            const newTickers = new Set(state.tickers)
            newTickers.delete(ticker)
            return {
                tickers: newTickers,
                items: state.items.filter((i) => i.ticker !== ticker),
            }
        })
        try {
            await apiClient.delete(`/user/watchlist/${ticker}/`)
        } catch {
            // Revert: re-fetch
            get().fetchWatchlist()
        }
    },

    toggleTicker: async (ticker: string) => {
        const { tickers, addTicker, removeTicker } = get()
        if (tickers.has(ticker)) {
            await removeTicker(ticker)
        } else {
            await addTicker(ticker)
        }
    },

    isWatchlisted: (ticker: string) => get().tickers.has(ticker),

    clear: () => set({ items: [], tickers: new Set(), isLoaded: false }),
}))
