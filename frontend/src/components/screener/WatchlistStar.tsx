import { memo } from 'react'
import { Star } from 'lucide-react'
import { useWatchlistStore } from '../../lib/store/watchlistStore'

interface WatchlistStarProps {
    ticker: string
}

function WatchlistStarComponent({ ticker }: WatchlistStarProps) {
    const isStarred = useWatchlistStore((state) => state.tickers.has(ticker))
    const toggleTicker = useWatchlistStore((state) => state.toggleTicker)

    return (
        <button
            onClick={(e) => {
                e.stopPropagation()
                toggleTicker(ticker)
            }}
            className="p-0.5 hover:scale-125 transition-transform cursor-pointer"
            aria-label={isStarred ? 'Remove from watchlist' : 'Add to watchlist'}
        >
            <Star
                size={14}
                className={
                    isStarred
                        ? 'fill-amber-400 text-amber-400'
                        : 'text-muted-foreground/40 hover:text-amber-400/60'
                }
            />
        </button>
    )
}

export const WatchlistStar = memo(WatchlistStarComponent)
