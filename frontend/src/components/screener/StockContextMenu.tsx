import { useState, useEffect, useRef, useCallback } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import { useWatchlistStore } from '../../lib/store/watchlistStore'
import { useAuthStore } from '../../lib/store/authStore'
import { useLanguageStore, t } from '../../lib/store/languageStore'


interface ContextMenuState {
    visible: boolean
    x: number
    y: number
    ticker: string
}

export function useStockContextMenu() {
    const [menu, setMenu] = useState<ContextMenuState>({
        visible: false, x: 0, y: 0, ticker: '',
    })

    const openMenu = useCallback((e: React.MouseEvent, ticker: string) => {
        e.preventDefault()
        setMenu({ visible: true, x: e.clientX, y: e.clientY, ticker })
    }, [])

    const closeMenu = useCallback(() => {
        setMenu(prev => ({ ...prev, visible: false }))
    }, [])

    return { menu, openMenu, closeMenu }
}

export function StockContextMenu({
    x, y, ticker, onClose,
}: { x: number; y: number; ticker: string; onClose: () => void }) {
    const ref = useRef<HTMLDivElement>(null)
    const isAuthenticated = useAuthStore(state => state.isAuthenticated)
    const isWatched = useWatchlistStore(state => state.tickers.has(ticker))
    const toggleTicker = useWatchlistStore(state => state.toggleTicker)
    const language = useLanguageStore(state => state.language)

    useEffect(() => {
        const handleClick = () => onClose()
        const handleKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
        document.addEventListener('mousedown', handleClick)
        document.addEventListener('keydown', handleKey)
        return () => {
            document.removeEventListener('mousedown', handleClick)
            document.removeEventListener('keydown', handleKey)
        }
    }, [onClose])

    // Adjust position to stay within viewport
    const style: React.CSSProperties = {
        position: 'fixed',
        left: x,
        top: y,
        zIndex: 9999,
    }

    return (
        <div
            ref={ref}
            style={style}
            className="min-w-[180px] bg-popover border border-border rounded-lg shadow-xl py-1 animate-in fade-in-0 zoom-in-95"
            onMouseDown={(e) => e.stopPropagation()}
        >
            {isAuthenticated && (
                <button
                    onClick={(e) => {
                        e.stopPropagation()
                        toggleTicker(ticker)
                        onClose()
                    }}
                    className="w-full flex items-center gap-2.5 px-3 py-2 text-sm text-foreground hover:bg-accent/50 transition-colors cursor-pointer"
                >
                    {isWatched ? (
                        <>
                            <EyeOff size={15} className="text-muted-foreground" />
                            {t('action.removeWatchlist', language) || 'Remove from watchlist'}
                        </>
                    ) : (
                        <>
                            <Eye size={15} className="text-primary" />
                            {t('action.addWatchlist', language) || 'Add to watchlist'}
                        </>
                    )}
                </button>
            )}
            {!isAuthenticated && (
                <div className="px-3 py-2 text-sm text-muted-foreground">
                    {t('action.loading', language) || 'Sign in to use watchlist'}
                </div>
            )}
        </div>
    )
}
