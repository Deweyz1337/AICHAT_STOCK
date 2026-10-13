import { useCallback, useEffect, useRef, useState } from 'react'

import {
    cancelChatV2Turn,
    createChatV2Turn,
    getChatV2Capabilities,
    getChatV2Turn,
    listChatV2ConversationTurns,
    waitForChatV2Turn,
    type ChatV2ApiError,
    type ChatV2Capability,
    type ChatV2Evidence,
    type ChatV2Event,
    type ChatV2Presentation,
    type ChatV2RoutingMetadata,
    type ChatV2Turn,
    type ChatV2Locale,
} from '../api/aiChatV2'
import { routeForCapability, routesForRoutingMetadata, type ChatRoute } from '../aiChatRouting'
import { useAuthStore } from '../store/authStore'

export interface ChatV2Message {
    id: string
    role: 'user' | 'assistant'
    text: string
    status: 'streaming' | 'completed' | 'failed' | 'cancelled'
    evidence: ChatV2Evidence[]
    state: string | null
    claims: Record<string, unknown>[]
    presentation: ChatV2Presentation | null
    routing: ChatV2RoutingMetadata | null
    degradation: string | null
    routeId: string | null
    routes: ChatRoute[]
    complexRevalidateAt?: number
    complexPhase?: string
}

interface ChatV2Error {
    code: string
    message: string
}

interface PendingTurn {
    turnId: string
    conversationId?: string
}

interface TranscriptPointer {
    conversationId: string
}

interface ChatOperation {
    id: number
    kind: 'hydrate' | 'send'
    controller: AbortController
    turnId: string | null
    cancelRequested: boolean
    owner: string
}

function currentOwner(): string {
    const auth = useAuthStore.getState()
    return auth.user ? `user:${auth.user.id}` : auth.isAuthenticated ? 'authenticated-pending' : 'guest'
}
const pendingTurnStorageKey = (locale: ChatV2Locale) => `ai_chat_v2_pending_turn:${locale}:${currentOwner()}`
const transcriptStorageKey = (locale: ChatV2Locale) => `ai_chat_v2_transcript:${locale}:${currentOwner()}`

function requestId(): string {
    return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function asChatError(error: unknown): ChatV2Error {
    const value = error as { code?: string; message?: string } | undefined
    return { code: value?.code || 'INTERNAL_ERROR', message: value?.message || 'Không thể hoàn tất yêu cầu chat.' }
}

function isAbortError(error: unknown): boolean {
    return (error as { name?: string } | null)?.name === 'AbortError'
}

function isTerminalTurn(turn: ChatV2Turn): boolean {
    return turn.status === 'completed' || turn.status === 'failed' || turn.status === 'cancelled'
}

function messageStatusFromTurn(turn: ChatV2Turn): ChatV2Message['status'] {
    if (turn.status === 'cancelled') return 'cancelled'
    if (turn.status === 'failed') return 'failed'
    if (turn.status === 'completed') return 'completed'
    return 'streaming'
}

function isObject(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null
}

function routingFromAnswer(answer: ChatV2Turn['answer']): ChatV2RoutingMetadata | null {
    const canonical = answer?.routing
    const compatibility = answer?.routing_metadata
    const routing = isObject(canonical) && (Object.keys(canonical).length > 0 || !isObject(compatibility))
        ? canonical
        : compatibility
    return isObject(routing) ? routing as ChatV2RoutingMetadata : null
}

function presentationFromRouting(routing: ChatV2RoutingMetadata | null): ChatV2Presentation | null {
    const presentation = routing?.presentation
    if (!isObject(presentation) || typeof presentation.version !== 'string') return null
    return presentation as ChatV2Presentation
}

export function isAnswerContentPresentation(presentation: ChatV2Presentation | null | undefined): boolean {
    return presentation?.version === 'answer-content-v1'
}

export function messageFromTurn(turn: ChatV2Turn, status: ChatV2Message['status'] = messageStatusFromTurn(turn)): ChatV2Message {
    const routing = routingFromAnswer(turn.answer)
    const routes = routesForRoutingMetadata(routing)
    const fallback = routeForCapability(turn.answer?.capability_id || turn.capability_id)
    return {
        id: turn.turn_id,
        role: 'assistant',
        text: turn.answer?.text || '',
        status,
        evidence: Array.isArray(turn.evidence) ? turn.evidence : [],
        state: turn.answer?.state ?? null,
        claims: Array.isArray(turn.answer?.claims) ? turn.answer.claims : [],
        presentation: presentationFromRouting(routing),
        routing,
        degradation: turn.answer?.degradation || null,
        routeId: routes.length ? routes.join('+') : fallback,
        routes,
        complexRevalidateAt: turn.capability_id === 'complex_question_answer'
            ? Math.min(Date.parse(turn.complex_revalidate_at || '') || Date.now(), Date.now() + 20000) : undefined,
    }
}

export function messagesFromTurns(turns: ChatV2Turn[]): ChatV2Message[] {
    return turns.flatMap((turn) => [
        {
            id: `server-user-${turn.turn_id}`,
            role: 'user' as const,
            text: turn.input_text || '',
            status: 'completed' as const,
            evidence: [],
            state: null,
            claims: [],
            presentation: null,
            routing: null,
            degradation: null,
            routeId: null,
            routes: [],
        },
        messageFromTurn(turn, messageStatusFromTurn(turn)),
    ])
}

function eventAnswerData(event: ChatV2Event): Record<string, unknown> {
    const nested = event.data.answer
    return isObject(nested) ? nested : event.data
}

/**
 * Merge only fields supplied by the server's event payload.  Token events are
 * normally text-only, while a future/replayed meta or done event may carry the
 * final answer metadata.  This keeps state, claims, and presentation intact
 * until the authoritative terminal snapshot arrives.
 */
export function applyChatEvent(message: ChatV2Message, event: ChatV2Event): ChatV2Message {
    const data = eventAnswerData(event)
    let next = message
    if (event.data.capability_id === 'complex_question_answer' && typeof event.data.phase === 'string') {
        next = { ...next, complexPhase: event.data.phase }
    }
    if (typeof data.state === 'string') next = { ...next, state: data.state }
    if (Array.isArray(data.claims)) next = { ...next, claims: data.claims as Record<string, unknown>[] }
    const rawRouting = data.routing ?? data.routing_metadata
    if (isObject(rawRouting)) {
        const routing = rawRouting as ChatV2RoutingMetadata
        next = { ...next, routing, presentation: presentationFromRouting(routing) }
    } else if (isObject(data.presentation) && typeof data.presentation.version === 'string') {
        const routing = { ...(next.routing || {}), presentation: data.presentation } as ChatV2RoutingMetadata
        next = { ...next, routing, presentation: data.presentation as ChatV2Presentation }
    }
    if (typeof data.degradation === 'string' || data.degradation === null) {
        next = { ...next, degradation: data.degradation as string | null }
    }
    const rawEvidence = event.data.evidence ?? data.evidence
    if (Array.isArray(rawEvidence)) next = { ...next, evidence: rawEvidence as ChatV2Evidence[] }
    if (event.event !== 'token') return next
    const rawToken = event.data.token
    const token = typeof rawToken === 'string'
        ? rawToken
        : isObject(event.data.answer) ? '' : typeof event.data.text === 'string' ? event.data.text : ''
    return token ? { ...next, text: `${next.text}${token}` } : next
}

function readPendingTurn(locale: ChatV2Locale): PendingTurn | null {
    try {
        const raw = sessionStorage.getItem(pendingTurnStorageKey(locale))
        if (!raw) return null
        const value = JSON.parse(raw) as Partial<PendingTurn>
        if (typeof value.turnId !== 'string' || !value.turnId) return null
        const pending = {
            turnId: value.turnId,
            conversationId: typeof value.conversationId === 'string' && value.conversationId
                ? value.conversationId
                : undefined,
        }
        // Migrate the old shape, which also persisted the full prompt.
        if ('userText' in value) writePendingTurn(locale, pending)
        return pending
    } catch {
        return null
    }
}

function writePendingTurn(locale: ChatV2Locale, turn: PendingTurn): void {
    try {
        sessionStorage.setItem(pendingTurnStorageKey(locale), JSON.stringify(turn))
    } catch {
        // Storage is an optional reconnect hint; the server remains authoritative.
    }
}

function clearPendingTurn(locale: ChatV2Locale): void {
    try {
        sessionStorage.removeItem(pendingTurnStorageKey(locale))
    } catch {
        // Ignore unavailable browser storage.
    }
}

function readTranscript(locale: ChatV2Locale): TranscriptPointer | null {
    try {
        const raw = sessionStorage.getItem(transcriptStorageKey(locale))
        if (!raw) return null
        const value = JSON.parse(raw) as { conversationId?: unknown }
        if (typeof value.conversationId !== 'string' || !value.conversationId) return null
        // Migrate legacy entries that included the complete transcript.
        sessionStorage.setItem(transcriptStorageKey(locale), JSON.stringify({ conversationId: value.conversationId }))
        return { conversationId: value.conversationId }
    } catch {
        return null
    }
}

function writeTranscript(locale: ChatV2Locale, conversationId: string): void {
    try {
        // Do not persist prompts or answers in script-readable storage.  The
        // owner-scoped conversation endpoint is the durable transcript source.
        sessionStorage.setItem(transcriptStorageKey(locale), JSON.stringify({ conversationId }))
    } catch {
        // Storage is optional; a refresh can still recover from a pending turn.
    }
}

function clearTranscript(locale: ChatV2Locale): void {
    try {
        sessionStorage.removeItem(transcriptStorageKey(locale))
    } catch {
        // Ignore unavailable browser storage.
    }
}

export function useAiChatV2({ ticker, locale = 'vi' }: { ticker?: string | null; locale?: ChatV2Locale }) {
    const owner = useAuthStore((auth) => auth.user ? `user:${auth.user.id}` : auth.isAuthenticated ? 'authenticated-pending' : 'guest')
    const [loadedOwner, setLoadedOwner] = useState<string | null>(null)
    const [validationTime, setValidationTime] = useState(Date.now())
    const [capabilities, setCapabilities] = useState<ChatV2Capability[]>([])
    const [capabilitiesLoading, setCapabilitiesLoading] = useState(true)
    const [capabilitiesLocale, setCapabilitiesLocale] = useState<ChatV2Locale | null>(null)
    const [messages, setMessages] = useState<ChatV2Message[]>([])
    const [conversationId, setConversationId] = useState<string | undefined>()
    const [activeTurnId, setActiveTurnId] = useState<string | null>(null)
    const [error, setError] = useState<ChatV2Error | null>(null)
    const [hydratedLocale, setHydratedLocale] = useState<ChatV2Locale | null>(null)
    const [operationBusy, setOperationBusy] = useState(false)
    const [pendingTurnId, setPendingTurnId] = useState<string | null>(null)
    const operationRef = useRef<ChatOperation | null>(null)
    const operationCounterRef = useRef(0)

    const beginOperation = useCallback((kind: ChatOperation['kind'], replace = false): ChatOperation | null => {
        if (operationRef.current && !replace) return null
        operationRef.current?.controller.abort()
        const operation: ChatOperation = {
            id: ++operationCounterRef.current,
            kind,
            controller: new AbortController(),
            turnId: null,
            cancelRequested: false,
            owner: currentOwner(),
        }
        operationRef.current = operation
        setOperationBusy(true)
        return operation
    }, [])

    const isCurrentOperation = useCallback((operation: ChatOperation): boolean => operationRef.current === operation && operation.owner === currentOwner(), [])

    const finishOperation = useCallback((operation: ChatOperation): void => {
        if (!isCurrentOperation(operation)) return
        operationRef.current = null
        setOperationBusy(false)
        setActiveTurnId(null)
    }, [isCurrentOperation])

    const replaceAssistant = useCallback((message: ChatV2Message) => {
        setMessages((current) => {
            const index = current.findIndex((item) => item.id === message.id)
            return index === -1 ? [...current, message] : current.map((item) => item.id === message.id ? message : item)
        })
    }, [])

    const updateAssistantFromTurn = useCallback((turn: ChatV2Turn) => {
        const status = messageStatusFromTurn(turn)
        setMessages((current) => current.map((item) => {
            if (item.id !== turn.turn_id) return item
            const next = messageFromTurn(turn, status)
            // A cancel_requested snapshot normally has no answer text yet;
            // retain already-rendered tokens until the terminal snapshot.
            return next.text || next.complexRevalidateAt !== undefined ? next : { ...next, text: item.text }
        }))
    }, [])

    const clearPendingIfTerminal = useCallback((turn: ChatV2Turn, pendingLocale: ChatV2Locale) => {
        if (!isTerminalTurn(turn)) return
        clearPendingTurn(pendingLocale)
        setPendingTurnId((current) => current === turn.turn_id ? null : current)
    }, [])

    const enabled = loadedOwner === owner && capabilitiesLocale === locale && capabilities.some((capability) => capability.status === 'enabled')
    const loading = loadedOwner !== owner || capabilitiesLoading || capabilitiesLocale !== locale || hydratedLocale !== locale
    const isStreaming = activeTurnId !== null
    const canSend = enabled && !loading && !operationBusy && pendingTurnId === null

    useEffect(() => {
        let active = true
        setCapabilitiesLoading(true)
        setCapabilitiesLocale(null)
        setCapabilities([])
        void getChatV2Capabilities(locale)
            .then((items) => {
                if (!active) return
                setCapabilities(items)
                setCapabilitiesLocale(locale)
            })
            .catch((cause) => {
                if (!active) return
                setCapabilities([])
                setCapabilitiesLocale(locale)
                setError(asChatError(cause))
            })
            .finally(() => {
                if (active) setCapabilitiesLoading(false)
            })
        return () => { active = false }
    }, [locale, owner])

    useEffect(() => {
        const operation = beginOperation('hydrate', true)
        if (!operation) return undefined

        setHydratedLocale(null)
        setLoadedOwner(owner)
        setActiveTurnId(null)
        setConversationId(undefined)
        setMessages([])
        setError(null)
        const transcript = readTranscript(locale)
        const pending = readPendingTurn(locale)
        setPendingTurnId(pending?.turnId || null)
        // A turn-only pointer comes from a durable 503 response.  Do not load
        // an older transcript until GET /turns/:id reveals its conversation.
        const conversationToLoad = pending ? pending.conversationId : transcript?.conversationId

        void (async () => {
            try {
                let turns: ChatV2Turn[] = []
                if (conversationToLoad) {
                    turns = await listChatV2ConversationTurns(conversationToLoad, operation.controller.signal)
                    if (!isCurrentOperation(operation)) return
                    setConversationId(conversationToLoad)
                    setMessages(messagesFromTurns(turns))
                }

                if (!isCurrentOperation(operation)) return
                // Full history is now in state before any reconnect begins.
                setHydratedLocale(locale)

                let recoveryTurn = pending ? turns.find((turn) => turn.turn_id === pending.turnId) : undefined
                if (pending && !recoveryTurn) {
                    recoveryTurn = await getChatV2Turn(pending.turnId, operation.controller.signal)
                    if (!isCurrentOperation(operation)) return
                    setConversationId(recoveryTurn.conversation_id)
                    writePendingTurn(locale, {
                        turnId: recoveryTurn.turn_id,
                        conversationId: recoveryTurn.conversation_id,
                    })
                    if (!turns.some((turn) => turn.turn_id === recoveryTurn?.turn_id)) {
                        setMessages((current) => [...current, {
                            id: `server-user-${recoveryTurn!.turn_id}`,
                            role: 'user',
                            text: recoveryTurn!.input_text || '',
                            status: 'completed',
                            evidence: [],
                            state: null,
                            claims: [],
                            presentation: null,
                            routing: null,
                            degradation: null,
                            routeId: null,
                            routes: [],
                        }, messageFromTurn(recoveryTurn!, messageStatusFromTurn(recoveryTurn!))])
                    }
                }
                if (!recoveryTurn) {
                    recoveryTurn = [...turns].reverse().find((turn) => !isTerminalTurn(turn))
                }

                if (!recoveryTurn) {
                    // A missing snapshot is not proof of completion.  Keep a
                    // pending pointer so a later refresh can reconcile it.
                    if (!pending) setPendingTurnId(null)
                    finishOperation(operation)
                    return
                }
                if (isTerminalTurn(recoveryTurn)) {
                    clearPendingIfTerminal(recoveryTurn, locale)
                    if (recoveryTurn.error) setError({ code: recoveryTurn.error.code, message: recoveryTurn.error.message || 'Chat turn failed.' })
                    finishOperation(operation)
                    return
                }

                operation.turnId = recoveryTurn.turn_id
                writePendingTurn(locale, { turnId: recoveryTurn.turn_id, conversationId: recoveryTurn.conversation_id })
                setPendingTurnId(recoveryTurn.turn_id)
                setActiveTurnId(recoveryTurn.turn_id)
                const finalTurn = await waitForChatV2Turn(recoveryTurn.turn_id, {
                    signal: operation.controller.signal,
                    locale,
                    after: recoveryTurn.sequence,
                    onEvent: (event) => {
                        if (!isCurrentOperation(operation)) return
                        setMessages((current) => current.map((item) => item.id === recoveryTurn!.turn_id
                            ? applyChatEvent(item, event)
                            : item))
                    },
                })
                if (!isCurrentOperation(operation)) return
                replaceAssistant(messageFromTurn(finalTurn, messageStatusFromTurn(finalTurn)))
                clearPendingIfTerminal(finalTurn, locale)
                if (finalTurn.error) setError({ code: finalTurn.error.code, message: finalTurn.error.message || 'Chat turn failed.' })
            } catch (cause) {
                if (!isCurrentOperation(operation)) return
                if (!isAbortError(cause)) {
                    setError(asChatError(cause))
                    // Keep a non-terminal pending pointer for an explicit
                    // retry/new-session choice; never claim it completed.
                    setHydratedLocale(locale)
                }
            } finally {
                finishOperation(operation)
            }
        })()

        return () => {
            if (isCurrentOperation(operation)) operation.controller.abort()
        }
    }, [beginOperation, clearPendingIfTerminal, finishOperation, isCurrentOperation, locale, owner, replaceAssistant])

    const protectedSnapshotKey = messages.filter((item) => item.status === 'completed' && item.complexRevalidateAt !== undefined)
        .map((item) => `${item.id}:${item.complexRevalidateAt}`).join('|')
    useEffect(() => {
        if (loadedOwner !== owner) return
        const protectedMessages = protectedSnapshotKey.split('|').filter(Boolean).map((entry) => {
            const split = entry.lastIndexOf(':')
            return { id: entry.slice(0, split), complexRevalidateAt: Number(entry.slice(split + 1)) }
        })
        if (!protectedMessages.length) return
        const controller = new AbortController()
        let active = true
        const refresh = async (force = false) => {
            setValidationTime(Date.now())
            for (const message of protectedMessages) {
                if (!force && message.complexRevalidateAt! > Date.now()) continue
                if (force) setMessages((current) => current.map((item) => item.id === message.id
                    ? { ...item, text: '', evidence: [], claims: [], presentation: null, routing: null } : item))
                try {
                    const turn = await getChatV2Turn(message.id, controller.signal)
                    if (active && currentOwner() === owner) replaceAssistant(messageFromTurn(turn))
                } catch {
                    if (active && currentOwner() === owner) setMessages((current) => current.map((item) => item.id === message.id
                        ? { ...item, text: '', evidence: [], claims: [], presentation: null, routing: null,
                            state: 'insufficient', degradation: 'source_authorization_changed',
                            complexRevalidateAt: Date.now() + 20000 } : item))
                }
            }
        }
        const due = Math.min(...protectedMessages.map((item) => item.complexRevalidateAt!))
        const timer = window.setTimeout(() => { void refresh() }, Math.max(1, due - Date.now()))
        const focus = () => { void refresh(true) }
        window.addEventListener('focus', focus)
        return () => { active = false; controller.abort(); window.clearTimeout(timer); window.removeEventListener('focus', focus) }
    }, [loadedOwner, protectedSnapshotKey, owner, replaceAssistant])

    useEffect(() => {
        if (hydratedLocale !== locale || !conversationId) return
        writeTranscript(locale, conversationId)
    }, [conversationId, hydratedLocale, locale])

    const sendMessage = useCallback(async (text: string, capabilityId?: string) => {
        const normalized = text.trim()
        if (!normalized || !canSend || operationRef.current || readPendingTurn(locale)) return
        const operation = beginOperation('send')
        if (!operation) return
        setError(null)
        const userMessage: ChatV2Message = {
            id: `user-${requestId()}`, role: 'user', text: normalized, status: 'completed', evidence: [], state: null, claims: [],
            presentation: null, routing: null, degradation: null, routeId: null,
            routes: [],
        }
        setMessages((current) => [...current, userMessage])
        let assistantTurnId: string | null = null
        try {
            const turn = await createChatV2Turn({
                text: normalized,
                ticker: ticker || undefined,
                conversation_id: conversationId,
                capability_id: capabilityId,
                idempotency_key: requestId(),
                locale,
            }, operation.controller.signal)
            if (!isCurrentOperation(operation)) return
            assistantTurnId = turn.turn_id
            operation.turnId = turn.turn_id
            setConversationId(turn.conversation_id)
            setActiveTurnId(turn.turn_id)
            writePendingTurn(locale, { turnId: turn.turn_id, conversationId: turn.conversation_id })
            setPendingTurnId(turn.turn_id)
            replaceAssistant(messageFromTurn(turn, messageStatusFromTurn(turn)))
            const finalTurn = await waitForChatV2Turn(turn.turn_id, {
                signal: operation.controller.signal,
                locale,
                onEvent: (event) => {
                    if (!isCurrentOperation(operation)) return
                    setMessages((current) => current.map((item) => item.id === turn.turn_id
                        ? applyChatEvent(item, event)
                        : item))
                },
            })
            if (!isCurrentOperation(operation)) return
            replaceAssistant(messageFromTurn(finalTurn, messageStatusFromTurn(finalTurn)))
            clearPendingIfTerminal(finalTurn, locale)
            if (finalTurn.error) setError({ code: finalTurn.error.code, message: finalTurn.error.message || 'Không thể hoàn tất yêu cầu chat.' })
        } catch (cause) {
            if (!isCurrentOperation(operation)) return
            if (!isAbortError(cause)) {
                const durableError = cause as ChatV2ApiError
                if (durableError.turnId) {
                    operation.turnId = durableError.turnId
                    assistantTurnId = durableError.turnId
                    const pointer = {
                        turnId: durableError.turnId,
                        conversationId: durableError.conversationId,
                    }
                    writePendingTurn(locale, pointer)
                    setPendingTurnId(durableError.turnId)
                    if (durableError.conversationId) setConversationId(durableError.conversationId)
                    replaceAssistant(durableError.turn
                        ? messageFromTurn(durableError.turn, messageStatusFromTurn(durableError.turn))
                        : {
                            id: durableError.turnId,
                            role: 'assistant',
                            text: '',
                            status: 'streaming',
                            evidence: [],
                            state: null,
                            claims: [],
                            presentation: null,
                            routing: null,
                            degradation: null,
                            routeId: null,
                            routes: [],
                        })
                }
                setError(asChatError(cause))
                if (assistantTurnId && !durableError.turnId) {
                    setMessages((current) => current.map((item) => item.id === assistantTurnId && item.status === 'streaming'
                        ? { ...item, status: 'failed' }
                        : item))
                }
            }
        } finally {
            finishOperation(operation)
        }
    }, [beginOperation, canSend, clearPendingIfTerminal, conversationId, finishOperation, isCurrentOperation, locale, replaceAssistant, ticker])

    const cancel = useCallback(async () => {
        const operation = operationRef.current
        const turnId = operation?.turnId || activeTurnId
        if (!operation || !turnId || operation.cancelRequested) return
        operation.cancelRequested = true
        try {
            // Keep the stream alive: a running turn first becomes
            // cancel_requested, and the worker later publishes cancelled.
            const turn = await cancelChatV2Turn(turnId, operation.controller.signal)
            if (!isCurrentOperation(operation)) return
            updateAssistantFromTurn(turn)
            clearPendingIfTerminal(turn, locale)
            if (turn.error) setError({ code: turn.error.code, message: turn.error.message || 'Chat turn failed.' })
        } catch (cause) {
            if (isCurrentOperation(operation) && !isAbortError(cause)) {
                operation.cancelRequested = false
                setError(asChatError(cause))
            }
        }
    }, [activeTurnId, clearPendingIfTerminal, isCurrentOperation, locale, updateAssistantFromTurn])

    const startNewConversation = useCallback(() => {
        if (operationRef.current || activeTurnId) return
        setConversationId(undefined)
        setMessages([])
        setError(null)
        setPendingTurnId(null)
        clearPendingTurn(locale)
        clearTranscript(locale)
    }, [activeTurnId, locale])

    return {
        capabilities,
        loading,
        messages: loadedOwner === owner ? messages.map((message) => message.status === 'completed'
            && message.complexRevalidateAt !== undefined && message.complexRevalidateAt <= validationTime
            ? { ...message, text: '', evidence: [], claims: [], presentation: null, routing: null } : message) : [],
        enabled,
        isStreaming,
        isBusy: operationBusy,
        canSend,
        error,
        sendMessage,
        cancel,
        startNewConversation,
    }
}
