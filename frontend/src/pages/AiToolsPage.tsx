import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Bot, Search } from 'lucide-react'

import { t, useLanguageStore } from '../lib/store/languageStore'
import { useRecentStore } from '../lib/store/recentStore'
import { AiChatPanel } from './company/AiChatPanel'
import { CompanyAiAnalysisSection } from './company/CompanyAiAnalysisSection'

export type AiToolsPanel = 'chatbot' | 'trading_agents'

interface AiToolsPageProps {
    initialPanel?: AiToolsPanel
}

export default function AiToolsPage({ initialPanel = 'chatbot' }: AiToolsPageProps) {
    const { ticker: tickerParam } = useParams<{ ticker?: string }>()
    const navigate = useNavigate()
    const language = useLanguageStore((state) => state.language)
    const lastViewedTicker = useRecentStore((state) => state.lastViewedTicker)
    const setLastViewedTicker = useRecentStore((state) => state.setLastViewedTicker)

    const ticker = initialPanel === 'trading_agents'
        ? tickerParam?.trim().toUpperCase() || ''
        : ''
    const [symbolInput, setSymbolInput] = useState(ticker || lastViewedTicker || '')
    const text = (key: string, fallback: string) => t(key, language) || fallback

    useEffect(() => {
        if (ticker) {
            setSymbolInput(ticker)
            setLastViewedTicker(ticker)
        }
    }, [ticker, setLastViewedTicker])

    const handleSubmit = (event?: FormEvent) => {
        event?.preventDefault()
        const normalized = symbolInput.trim().toUpperCase()
        if (!normalized) return
        navigate(`/ai/trading-agents/${encodeURIComponent(normalized)}`)
    }

    const openPanel = (panel: AiToolsPanel) => {
        if (panel === 'chatbot') {
            navigate('/ai')
            return
        }
        navigate(ticker ? `/ai/trading-agents/${encodeURIComponent(ticker)}` : '/ai/trading-agents')
    }

    return (
        <div data-page-scroll="true" className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto bg-background text-foreground">
            <div className="mx-auto max-w-[1664px] px-4 py-4 pb-10 sm:px-6 sm:py-5 lg:px-8">
                <div className="mb-3 border-b border-[#2a2a2a] pb-3">
                    <div className="flex items-center gap-2 text-sm font-semibold text-[#ffb800]">
                        <Bot className="h-4 w-4" />
                        <span>{text('nav.aiTools', 'AI TOOLS')}</span>
                        {initialPanel === 'trading_agents' && ticker ? (
                            <span className="text-foreground">· {ticker}</span>
                        ) : null}
                    </div>
                    <p className="mt-1 text-sm text-muted-foreground">
                        {initialPanel === 'chatbot'
                            ? text('aiTools.chat.description', 'Ask general questions or request market and company research in natural language.')
                            : text('aiTools.enterSymbol', 'Enter a symbol to run Trading Agents.')}
                    </p>
                </div>

                <div className="mb-4 inline-flex flex-wrap gap-0.5 border border-[#2a2a2a] bg-[#151515] p-0.5">
                    <button
                        type="button"
                        onClick={() => openPanel('chatbot')}
                        className={`px-3 py-1.5 text-xs font-semibold transition-colors ${
                            initialPanel === 'chatbot'
                                ? 'border border-[#ffb800]/40 bg-[#ffb800]/20 text-[#ffb800]'
                                : 'text-muted-foreground hover:text-foreground'
                        }`}
                    >
                        {text('aiTools.panel.chatbot', 'CHATBOT')}
                    </button>
                    <button
                        type="button"
                        onClick={() => openPanel('trading_agents')}
                        className={`px-3 py-1.5 text-xs font-semibold transition-colors ${
                            initialPanel === 'trading_agents'
                                ? 'bg-[#e2e2e2] text-black'
                                : 'text-muted-foreground hover:text-foreground'
                        }`}
                    >
                        {text('aiTools.panel.tradingAgents', 'TRADING AGENTS')}
                    </button>
                </div>

                {initialPanel === 'chatbot' ? (
                    <AiChatPanel language={language} ticker={null} />
                ) : (
                    <div className="space-y-3">
                        <form
                            onSubmit={handleSubmit}
                            className="flex w-full max-w-sm items-center gap-2"
                        >
                            <div className="relative min-w-0 flex-1">
                                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#d5c4ab]" />
                                <input
                                    type="text"
                                    value={symbolInput}
                                    onChange={(e) => setSymbolInput(e.target.value.toUpperCase())}
                                    placeholder={text('aiTools.symbolPlaceholder', 'Ticker')}
                                    autoCapitalize="characters"
                                    autoComplete="off"
                                    spellCheck={false}
                                    className="h-10 w-full border border-[#2a2a2a] bg-[#0a0a0a] pl-8 pr-3 text-sm font-semibold tracking-wide text-[#e2e2e2] placeholder:text-[#d5c4ab]/50 focus:border-[#ffb800] focus:outline-none"
                                    aria-label={text('aiTools.symbolPlaceholder', 'Ticker')}
                                />
                            </div>
                            <button
                                type="submit"
                                className="inline-flex h-10 shrink-0 items-center justify-center border border-[#ffb800]/50 bg-[#ffb800] px-4 text-sm font-bold text-black transition-colors hover:bg-[#ffd45a]"
                            >
                                {text('aiTools.go', 'Go')}
                            </button>
                        </form>

                        {ticker ? (
                            <div className="border border-[#2a2a2a] bg-[#111111] p-3 sm:p-4">
                                <CompanyAiAnalysisSection ticker={ticker} language={language} />
                            </div>
                        ) : (
                            <div className="border border-dashed border-[#2a2a2a] px-4 py-12 text-center text-sm text-muted-foreground">
                                {text('aiTools.enterSymbol', 'Enter a symbol to run Trading Agents.')}
                            </div>
                        )}
                    </div>
                )}
            </div>
        </div>
    )
}
