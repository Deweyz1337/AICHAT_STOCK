import { useEffect, useRef, useState } from 'react'
import { Bot, Loader2, RotateCcw, Send, Square } from 'lucide-react'

import { capabilityForChatRoute, type ChatRouteMode } from '../../lib/aiChatRouting'
import { useAiChatV2 } from '../../lib/hooks/useAiChatV2'
import { ChatMarkdown } from './ChatMarkdown'
import { ChatSources } from './ChatSources'
import { chatNoticeKind } from '../../lib/aiChatPresentation'
import { getLanguageLocale, t, type Language } from '../../lib/store/languageStore'

interface AiChatPanelProps {
    language: Language
    ticker?: string | null
}

function errorMessage(code: string, fallback: string, language: Language): string {
    const keys: Record<string, string> = {
        CAPABILITY_DISABLED: 'aiTools.chat.error.disabled',
        QUEUE_FULL: 'aiTools.chat.error.busy',
        INVALID_REQUEST: 'aiTools.chat.error.generic',
        UNAUTHENTICATED: 'aiTools.chat.error.generic',
        CONVERSATION_UNAVAILABLE: 'aiTools.chat.error.conversationUnavailable',
    }
    return (keys[code] && t(keys[code], language)) || fallback
}

function degradationMessage(value: string, language: Language): string {
    const keys: Record<string, string> = {
        clarify: 'aiTools.chat.degradation.clarify',
        partial: 'aiTools.chat.degradation.partial',
        insufficient_data: 'aiTools.chat.degradation.insufficient',
        no_eligible_coverage: 'aiTools.chat.degradation.insufficient',
        obligations_incomplete: 'aiTools.chat.degradation.partial',
        semantic_validation_failed: 'aiTools.chat.degradation.insufficient',
        previous_turn_evidence_unavailable: 'aiTools.chat.degradation.insufficient',
        empty_result: 'aiTools.chat.degradation.empty',
    }
    return t(keys[value] || 'aiTools.chat.degradation.insufficient', language)
}

function ChatNotice({ text, degradation, evidenceCount, policy, language }: {
    text: string
    degradation: string | null
    evidenceCount: number
    policy: Parameters<typeof chatNoticeKind>[3]
    language: Language
}) {
    const kind = chatNoticeKind(text, degradation, evidenceCount, policy)
    if (!kind) return null
    const message = kind === 'partial' ? t('aiTools.chat.degradation.partial', language)
        : kind === 'insufficient' ? t('aiTools.chat.degradation.insufficient', language)
            : degradationMessage(degradation!, language)
    return <p className="mt-3 border-l-2 border-amber-400 pl-2 text-xs text-amber-100">{message}</p>
}

export function AiChatPanel({ language, ticker = null }: AiChatPanelProps) {
    const text = (key: string, fallback: string) => t(key, language) || fallback
    const chat = useAiChatV2({ ticker, locale: getLanguageLocale(language) as 'vi' | 'en' | 'zh-CN' | 'zh-TW' })
    const [draft, setDraft] = useState('')
    const [routeMode, setRouteMode] = useState<ChatRouteMode>('auto')
    const scrollRef = useRef<HTMLDivElement>(null)
    const r2Enabled = chat.capabilities.some(
        (capability) => capability.capability_id === 'document_explanation' && capability.status === 'enabled',
    )

    useEffect(() => {
        if (!r2Enabled && routeMode === 'r2') setRouteMode('auto')
    }, [r2Enabled, routeMode])

    useEffect(() => {
        const target = scrollRef.current
        if (target) target.scrollTop = target.scrollHeight
    }, [chat.messages, chat.isStreaming])

    const submit = () => {
        if (!draft.trim() || !chat.canSend) return
        const value = draft
        setDraft('')
        void chat.sendMessage(value, capabilityForChatRoute(routeMode))
    }

    return (
        <section className="flex min-h-[480px] flex-col border border-[#2a2a2a] bg-[#151515]" aria-label="AI Chat">
            <header className="flex flex-wrap items-center gap-2 border-b border-[#2a2a2a] px-4 py-3">
                <Bot className="h-4 w-4 text-[#ffb800]" />
                <h2 className="text-sm font-semibold text-[#ffb800]">{text('aiTools.chat.title', 'CHATBOT')}</h2>
                <button
                    type="button"
                    aria-pressed={routeMode === 'auto'}
                    onClick={() => setRouteMode('auto')}
                    disabled={chat.isBusy}
                    className={routeMode === 'auto'
                        ? 'border border-emerald-500/50 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-200'
                        : 'border border-[#2a2a2a] bg-[#0a0a0a] px-2 py-0.5 text-[11px] text-muted-foreground'}
                >
                    AUTO
                </button>
                {r2Enabled ? (
                    <button
                        type="button"
                        aria-pressed={routeMode === 'r2'}
                        onClick={() => setRouteMode('r2')}
                        disabled={chat.isBusy}
                        className={routeMode === 'r2'
                            ? 'border border-sky-400/50 bg-sky-400/15 px-2 py-0.5 text-[11px] font-semibold text-sky-100'
                            : 'border border-[#2a2a2a] bg-[#0a0a0a] px-2 py-0.5 text-[11px] text-muted-foreground'}
                        title="Tra cứu bằng chứng trong báo cáo tài chính đã lập chỉ mục"
                    >
                        R2 BCTC
                    </button>
                ) : null}
                {ticker ? <span className="border border-[#ffb800]/40 bg-[#ffb800]/10 px-2 py-0.5 text-[11px] font-bold text-[#ffb800]">{ticker}</span> : null}
                <button
                    type="button"
                    onClick={chat.startNewConversation}
                    disabled={chat.isBusy}
                    className="ml-auto inline-flex h-8 items-center gap-1 border border-[#2a2a2a] bg-[#0a0a0a] px-2 text-[11px] text-muted-foreground hover:text-foreground disabled:opacity-50"
                >
                    <RotateCcw className="h-3 w-3" /> {text('aiTools.chat.newSession', 'New chat')}
                </button>
            </header>

            <div ref={scrollRef} className="flex min-h-[300px] flex-1 flex-col gap-3 overflow-y-auto px-4 py-4">
                {chat.loading ? <div className="m-auto flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" />{text('aiTools.chat.loadingSession', 'Loading chat…')}</div> : null}
                {!chat.loading && !chat.enabled ? <div className="m-auto max-w-lg border border-dashed border-[#2a2a2a] p-4 text-center text-sm text-muted-foreground">{text('aiTools.chat.disabledBody', 'Chat R1 is not enabled in this environment.')}</div> : null}
                {!chat.loading && chat.enabled && chat.messages.length === 0 ? (
                    <div className="m-auto max-w-lg text-center text-sm text-muted-foreground">
                        <p>{text('aiTools.chat.emptyReady', 'Ask about market data, financial metrics, screening, or investing concepts.')}</p>
                        <p className="mt-2 text-xs">{text('aiTools.chat.description', 'Answers use governed data and are not investment advice.')}</p>
                    </div>
                ) : null}
                {chat.messages.map((message) => (
                    <article key={message.id} className={message.role === 'user' ? 'ml-8 min-w-0 border border-[#2a2a2a] bg-[#1a1a1a] p-3 text-sm' : 'mr-4 min-w-0 border border-[#2a2a2a] bg-[#0f0f0f] p-3 text-sm'}>
                        <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                            {message.role === 'user' ? text('aiTools.chat.roleUser', 'You') : text('aiTools.chat.roleAssistant', 'Assistant')}
                            {message.role === 'assistant' && message.routeId ? ` · ${message.routeId}` : ''}
                            {message.status === 'streaming' ? ' · …' : ''}
                            {message.status === 'cancelled' ? ' · stopped' : ''}
                            {message.status === 'failed' ? ' · failed' : ''}
                        </div>
                        {message.role === 'assistant'
                            ? <ChatMarkdown
                                text={message.text || (message.status === 'streaming'
                                    ? message.routeId?.includes('R4') ? text('aiTools.chat.complexThinking', 'Đang phân tích câu hỏi và kiểm tra nguồn…')
                                        : text('aiTools.chat.thinking', 'Processing…') : '')}
                                policy={message.presentation}
                            />
                            : <div className="whitespace-pre-wrap break-words">{message.text}</div>}
                        <ChatNotice text={message.text} degradation={message.degradation} evidenceCount={message.evidence.length}
                            policy={message.presentation} language={language} />
                        <ChatSources evidence={message.evidence} claims={message.claims} presentation={message.presentation}
                            title={text('aiTools.chat.evidence', 'Sources and data scope')}
                            pageLabel={language === 'vi' ? 'trang' : language === 'en' ? 'page' : '页'}
                            documentLabel={language === 'vi' ? 'tài liệu' : language === 'en' ? 'document(s)' : '文档'}
                            locationLabel={language === 'vi' ? 'vị trí trích dẫn' : language === 'en' ? 'citation location(s)' : '个引用位置'}
                            excerptLabel={language === 'vi' ? 'Xem trích đoạn bằng chứng' : language === 'en' ? 'View evidence excerpt' : '查看证据摘录'} />
                    </article>
                ))}
                {chat.error ? <p role="alert" className="border border-red-500/30 bg-red-500/10 p-2 text-xs text-red-100">{errorMessage(chat.error.code, chat.error.message, language)}</p> : null}
            </div>

            <footer className="flex items-center gap-2 border-t border-[#2a2a2a] p-3">
                <input
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); submit() } }}
                    disabled={!chat.canSend}
                    placeholder={chat.loading ? text('aiTools.chat.loadingSession', 'Connecting…') : text('aiTools.chat.placeholder', 'Type a message…')}
                    aria-label={text('aiTools.chat.placeholder', 'Type a message for AI Chat')}
                    className="h-10 flex-1 border border-[#2a2a2a] bg-[#0a0a0a] px-3 text-sm text-foreground placeholder:text-[#666] disabled:cursor-not-allowed"
                />
                {chat.isStreaming ? (
                    <button type="button" onClick={() => void chat.cancel()} className="inline-flex h-10 items-center gap-1.5 border border-amber-500/40 bg-amber-500/10 px-3 text-sm font-semibold text-amber-100"><Square className="h-3.5 w-3.5" />Stop</button>
                ) : (
                    <button type="button" disabled={!draft.trim() || !chat.canSend} onClick={submit} className="inline-flex h-10 items-center gap-1.5 border border-[#3a3a3a] bg-[#2a2a2a] px-3 text-sm font-semibold text-[#ccc] disabled:cursor-not-allowed disabled:text-[#777]"><Send className="h-3.5 w-3.5" />{text('aiTools.chat.send', 'Send')}</button>
                )}
            </footer>
        </section>
    )
}
