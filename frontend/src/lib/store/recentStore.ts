import { create } from "zustand";
import { persist } from "zustand/middleware";

const MAX_RECENT = 10;

interface RecentState {
  lastViewedTicker: string | null;
  /** Most-recent first, uppercased tickers. */
  recentTickers: string[];
  setLastViewedTicker: (ticker: string) => void;
}

function pushRecent(list: string[], ticker: string): string[] {
  const normalized = ticker.trim().toUpperCase();
  if (!normalized) return list;
  return [normalized, ...list.filter((item) => item !== normalized)].slice(0, MAX_RECENT);
}

export const useRecentStore = create<RecentState>()(
  persist(
    (set) => ({
      lastViewedTicker: null,
      recentTickers: [],
      setLastViewedTicker: (ticker) =>
        set((state) => {
          const recentTickers = pushRecent(state.recentTickers, ticker);
          return {
            lastViewedTicker: recentTickers[0] ?? null,
            recentTickers,
          };
        }),
    }),
    {
      name: "tradingweb-recent-storage",
      version: 2,
      migrate: (persisted) => {
        const data = (persisted ?? {}) as Partial<RecentState>;
        const last = data.lastViewedTicker?.trim().toUpperCase() || null;
        const fromList = Array.isArray(data.recentTickers)
          ? data.recentTickers.map((t) => String(t).trim().toUpperCase()).filter(Boolean)
          : [];
        const recentTickers = last
          ? pushRecent(fromList, last)
          : fromList.slice(0, MAX_RECENT);
        return {
          lastViewedTicker: recentTickers[0] ?? last,
          recentTickers,
        };
      },
    },
  ),
);
