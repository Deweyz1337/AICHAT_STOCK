/** R1 clean Chat v2 client.
 *
 * This module is intentionally isolated from the legacy session/message API.
 * It becomes the serving client only after the v2 cutover gate is approved.
 */
import { API_BASE_URL } from './base'
import { useAuthStore } from '../store/authStore'

function buildChatV2Url(path: string): string {
    const v2Base = API_BASE_URL.replace(/\/api\/v1$/, '/api/v2')
    const normalizedPath = path.startsWith('/') ? path : `/${path}`
    return `${v2Base}/ai/chat${normalizedPath}`
}

function csrfHeaders(): Record<string, string> {
    if (typeof document === 'undefined') return {}
    const token = document.cookie
        .split(';')
        .map((item) => item.trim())
        .find((item) => item.startsWith('csrftoken='))
        ?.slice('csrftoken='.length)
    return token ? { 'X-CSRFToken': decodeURIComponent(token) } : {}
}

export type ChatV2CapabilityStatus = 'enabled' | 'disabled' | 'gated'
export type ChatV2TurnStatus = 'admitted' | 'queued' | 'running' | 'completed' | 'failed' | 'cancel_requested' | 'cancelled'
export type ChatV2EventName = 'meta' | 'token' | 'done' | 'error'
export type ChatV2Locale = 'vi' | 'en' | 'zh-CN' | 'zh-TW'

export interface ChatV2Capability {
    capability_id: string
    version: string
    title: string
    status: ChatV2CapabilityStatus
    execution_mode: 'sync' | 'async'
    source_class: string
    owner: string
    max_steps: number
    max_llm_calls: number
    release_train: 'R1' | 'R2' | 'R3' | 'R4' | 'DEFERRED'
}

let chatApiSessionBootstrap: Promise<void> | null = null
let chatApiSessionReady = false
let chatRefreshPromise: Promise<string | null> | null = null
let chatGuestBootstrap: Promise<void> | null = null

async function renewGuestChatSession(): Promise<void> {
    if (!chatGuestBootstrap) {
        chatGuestBootstrap = fetch(buildChatV2Url('/capabilities'), {
            credentials: 'include',
            headers: { Accept: 'application/json' },
        }).then((response) => {
            if (!response.ok) throw new Error('Guest chat session bootstrap failed')
        }).finally(() => { chatGuestBootstrap = null })
    }
    return chatGuestBootstrap
}

async function ensureChatApiSession(): Promise<void> {
    // API_SESSION_GATE is shared with the main API.  The Chat client uses raw
    // fetch (not the Axios interceptor), so bootstrap it explicitly before a
    // request; this is a no-op when the gate is disabled.
    if (chatApiSessionReady) return
    if (!chatApiSessionBootstrap) {
        chatApiSessionBootstrap = fetch(`${API_BASE_URL}/core/health/`, {
            credentials: 'include',
            headers: { Accept: 'application/json' },
        })
            .then((response) => {
                if (!response.ok) throw new Error('API session bootstrap failed')
                chatApiSessionReady = true
            })
            .catch((error) => {
                chatApiSessionReady = false
                throw error
            })
            .finally(() => { chatApiSessionBootstrap = null })
    }
    return chatApiSessionBootstrap
}

async function refreshChatToken(): Promise<string | null> {
    if (!chatRefreshPromise) {
        chatRefreshPromise = useAuthStore.getState().refreshToken()
            .then((token) => token || null)
            .catch(() => null)
            .finally(() => { chatRefreshPromise = null })
    }
    return chatRefreshPromise
}

function withChatAuth(init?: RequestInit): RequestInit {
    const headers = new Headers(init?.headers)
    const token = useAuthStore.getState().accessToken
    if (token) headers.set('Authorization', `Bearer ${token}`)
    return { ...init, headers }
}

async function chatFetch(
    input: RequestInfo | URL,
    init?: RequestInit,
    allowRefresh = true,
    allowSessionRetry = true,
): Promise<Response> {
    await ensureChatApiSession()
    const authenticatedInit = withChatAuth(init)
    const hadAuthorization = new Headers(authenticatedInit.headers).has('Authorization')
    const response = await fetch(input, authenticatedInit)
    if (response.status === 403 && allowSessionRetry) {
        const body = await response.clone().json().catch(() => ({})) as { error?: { code?: string } }
        if (body.error?.code === 'api_session_required') {
            chatApiSessionReady = false
            await ensureChatApiSession()
            return chatFetch(input, init, allowRefresh, false)
        }
    }
    if (response.status !== 401 || !allowRefresh) return response
    if (!hadAuthorization) {
        const body = await response.clone().json().catch(() => ({})) as { error?: { code?: string } }
        if (body.error?.code !== 'UNAUTHENTICATED' || String(input) === buildChatV2Url('/capabilities')) return response
        // The public catalog issues the guest binding; health only bootstraps
        // the API gate. Preserve the request and conversation ownership checks.
        await renewGuestChatSession()
        return chatFetch(input, init, false, allowSessionRetry)
    }
    // Match the main API's bounded refresh behavior without an unbounded
    // interceptor loop. Request bodies in this module are JSON strings and
    // remain replayable for the single retry.
    const token = await refreshChatToken()
    if (!token) return response
    return chatFetch(input, init, false, allowSessionRetry)
}

export interface ChatV2Skill {
    skill_id: string
    version: string
    title: string
    status: ChatV2CapabilityStatus
    execution_mode: 'sync' | 'async'
    allowed_capabilities: string[]
    max_steps: number
    max_llm_calls: number
    owner: string
}

export interface ChatV2Evidence {
    evidence_id: string
    source_type: string
    source_ref: string
    claim_scope: string
    metadata: Record<string, unknown>
}

export type ChatV2Claim = Record<string, unknown>

export interface ChatV2PresentationBlock {
    block_id?: string
    type?: string
    claim_ids?: string[]
    evidence_ids?: string[]
    [key: string]: unknown
}

export interface ChatV2Presentation {
    version: string
    blocks?: ChatV2PresentationBlock[]
    [key: string]: unknown
}

export interface ChatV2RoutingMetadata {
    selected_routes?: unknown
    presentation?: ChatV2Presentation | null
    [key: string]: unknown
}

export interface ChatV2Answer {
    state: string
    capability_id: string
    text: string
    claims?: Record<string, unknown>[]
    degradation?: string | null
    /** Canonical API name: views._turn_payload maps Answer.routing_metadata here. */
    routing?: ChatV2RoutingMetadata | null
    /** Compatibility for clients/replays that expose the domain name directly. */
    routing_metadata?: ChatV2RoutingMetadata | null
}

export interface ChatV2Turn {
    turn_id: string
    conversation_id: string
    input_text: string
    status: ChatV2TurnStatus
    sequence: number
    capability_id: string
    answer: ChatV2Answer | null
    error: { code: string; message?: string } | null
    evidence: ChatV2Evidence[]
    events_url: string
    complex_revalidate_at?: string
}

export interface ChatV2Conversation {
    conversation_id: string
    status: 'active' | 'archived'
    title: string
    locale: string
    turn_count: number
    created_at: string
    updated_at: string
}

export interface ChatV2Pagination {
    limit: number
    offset: number
    next_offset: number | null
    has_more: boolean
}

export interface ChatV2PageOptions {
    limit?: number
    offset?: number
}

export interface ChatV2TurnInput {
    text: string
    idempotency_key: string
    conversation_id?: string
    capability_id?: string
    ticker?: string
    known_as_of?: string
    locale?: ChatV2Locale
}

export interface ChatV2Event {
    sequence: number
    event: ChatV2EventName
    data: Record<string, unknown>
}

export interface WaitForChatV2TurnOptions {
    signal?: AbortSignal
    locale?: ChatV2Locale
    after?: number
    onEvent?: (event: ChatV2Event) => void
    maxReconnectAttempts?: number
    retryDelaysMs?: readonly number[]
}

const DEFAULT_RETRY_DELAYS_MS = [250, 500, 1000, 2000, 3000] as const
const DEFAULT_CREATE_RETRY_DELAYS_MS = [250, 500, 1000] as const

export interface ChatV2ApiError extends Error {
    code?: string
    status?: number
    retryable?: boolean
    turnId?: string
    conversationId?: string
    turn?: ChatV2Turn
    reconciliationError?: unknown
}

interface ChatResponseContext {
    /**
     * Set only for requests whose endpoint explicitly scopes the operation to
     * an existing conversation.  The server intentionally uses the same
     * NOT_FOUND code for an unavailable or inaccessible conversation, so the
     * client must retain that endpoint context without treating every 404 as
     * a stale session.
     */
    conversationId?: string
}

function asTurn(value: unknown): ChatV2Turn | undefined {
    if (!value || typeof value !== 'object') return undefined
    const turn = value as Partial<ChatV2Turn>
    if (typeof turn.turn_id !== 'string' || typeof turn.conversation_id !== 'string') return undefined
    return turn as ChatV2Turn
}

async function parseResponse<T>(response: Response, context?: ChatResponseContext): Promise<T> {
    const body = await response.json().catch(() => ({})) as Record<string, unknown>
    if (!response.ok) {
        const error = body.error as { code?: string; message?: string } | undefined
        const durableTurn = asTurn(body.turn) || asTurn(body)
        const conversationUnavailable = response.status === 404
            && error?.code === 'NOT_FOUND'
            && typeof context?.conversationId === 'string'
            && context.conversationId.length > 0
        const err = new Error(error?.message || 'Chat request failed') as ChatV2ApiError
        err.code = conversationUnavailable ? 'CONVERSATION_UNAVAILABLE' : error?.code || 'INTERNAL_ERROR'
        err.status = response.status
        err.retryable = typeof error === 'object' && error !== null && 'retryable' in error
            ? Boolean((error as { retryable?: unknown }).retryable)
            : undefined
        err.turn = durableTurn
        err.turnId = durableTurn?.turn_id || (typeof body.turn_id === 'string' ? body.turn_id : undefined)
        err.conversationId = durableTurn?.conversation_id
            || (typeof body.conversation_id === 'string' ? body.conversation_id : undefined)
            || (conversationUnavailable ? context?.conversationId : undefined)
        throw err
    }
    return body as T
}

export async function getChatV2Capabilities(locale: ChatV2Locale = 'vi'): Promise<ChatV2Capability[]> {
    const response = await chatFetch(buildChatV2Url('/capabilities'), { credentials: 'include', headers: { 'X-Chat-Locale': locale } })
    const payload = await parseResponse<{ capabilities: ChatV2Capability[] }>(response)
    return payload.capabilities
}

export async function getChatV2Skills(): Promise<ChatV2Skill[]> {
    const response = await chatFetch(buildChatV2Url('/skills'), { credentials: 'include' })
    const payload = await parseResponse<{ skills: ChatV2Skill[] }>(response)
    return payload.skills
}

function pageQuery(options: ChatV2PageOptions = {}): string {
    const params = new URLSearchParams()
    if (options.limit !== undefined) params.set('limit', String(options.limit))
    if (options.offset !== undefined) params.set('offset', String(options.offset))
    const query = params.toString()
    return query ? `?${query}` : ''
}

export async function listChatV2ConversationsPage(options: ChatV2PageOptions = {}): Promise<{
    conversations: ChatV2Conversation[]
    pagination: ChatV2Pagination
}> {
    const response = await chatFetch(buildChatV2Url(`/conversations${pageQuery(options)}`), { credentials: 'include' })
    return parseResponse<{ conversations: ChatV2Conversation[]; pagination: ChatV2Pagination }>(response)
}

export async function listChatV2Conversations(): Promise<ChatV2Conversation[]> {
    const payload = await listChatV2ConversationsPage()
    return payload.conversations
}

export async function createChatV2Conversation(title = ''): Promise<ChatV2Conversation> {
    const response = await chatFetch(buildChatV2Url('/conversations'), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
        body: JSON.stringify({ title }),
    })
    return parseResponse<ChatV2Conversation>(response)
}

export async function listChatV2ConversationTurnsPage(
    conversationId: string,
    options: ChatV2PageOptions = {},
    signal?: AbortSignal,
): Promise<{ turns: ChatV2Turn[]; pagination: ChatV2Pagination }> {
    const url = buildChatV2Url(`/conversations/${encodeURIComponent(conversationId)}/turns${pageQuery(options)}`)
    const response = await chatFetch(
        url,
        { credentials: 'include', signal },
    )
    const payload = await parseResponse<{ turns: ChatV2Turn[]; pagination: ChatV2Pagination }>(response, { conversationId })
    return payload
}

export async function listChatV2ConversationTurns(conversationId: string, signal?: AbortSignal): Promise<ChatV2Turn[]> {
    const payload = await listChatV2ConversationTurnsPage(conversationId, {}, signal)
    return payload.turns
}

export async function createChatV2Turn(
    input: ChatV2TurnInput,
    signal?: AbortSignal,
    retryDelaysMs: readonly number[] = DEFAULT_CREATE_RETRY_DELAYS_MS,
): Promise<ChatV2Turn> {
    let durableTurnId: string | undefined
    let durableTurn: ChatV2Turn | undefined
    const responseContext: ChatResponseContext = input.conversation_id
        ? { conversationId: input.conversation_id }
        : {}

    for (let attempt = 0; ; attempt += 1) {
        throwIfAborted(signal)
        try {
            const response = await chatFetch(buildChatV2Url('/turns'), {
                method: 'POST',
                credentials: 'include',
                headers: {
                    'Content-Type': 'application/json',
                    Accept: 'application/json',
                    'Idempotency-Key': input.idempotency_key,
                    'X-Chat-Locale': input.locale || 'vi',
                    ...csrfHeaders(),
                },
                body: JSON.stringify(input),
                signal,
            })
            return await parseResponse<ChatV2Turn>(response, responseContext)
        } catch (cause) {
            if (isAbortError(cause) || signal?.aborted) throw cause
            const error = cause as ChatV2ApiError
            if (error.turnId) durableTurnId = error.turnId
            if (error.turn) durableTurn = error.turn
            const queueUnavailable = error.code === 'QUEUE_UNAVAILABLE'
                && error.status === 503
                && error.retryable !== false
            if (!queueUnavailable || attempt >= retryDelaysMs.length) {
                if (durableTurnId) {
                    try {
                        return await getChatV2Turn(durableTurnId, signal)
                    } catch (reconciliationError) {
                        if (isAbortError(reconciliationError) || signal?.aborted) throw reconciliationError
                        error.turnId = durableTurnId
                        error.turn = error.turn || durableTurn
                        error.conversationId = error.conversationId || durableTurn?.conversation_id
                        error.reconciliationError = reconciliationError
                    }
                }
                throw error
            }
            await waitForRetry(retryDelaysMs[attempt] || 0, signal)
        }
    }
}

export async function getChatV2Turn(turnId: string, signal?: AbortSignal): Promise<ChatV2Turn> {
    const response = await chatFetch(buildChatV2Url(`/turns/${encodeURIComponent(turnId)}`), { credentials: 'include', signal })
    return parseResponse<ChatV2Turn>(response)
}

export async function cancelChatV2Turn(turnId: string, signal?: AbortSignal): Promise<ChatV2Turn> {
    const response = await chatFetch(buildChatV2Url(`/turns/${encodeURIComponent(turnId)}/cancel`), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
        signal,
    })
    return parseResponse<ChatV2Turn>(response)
}

export async function streamChatV2Events(
    turnId: string,
    handlers: { onEvent?: (event: ChatV2Event) => void; signal?: AbortSignal; after?: number; locale?: ChatV2Locale } = {},
): Promise<void> {
    const after = handlers.after && handlers.after > 0 ? `?after=${encodeURIComponent(String(handlers.after))}` : ''
    const response = await chatFetch(buildChatV2Url(`/turns/${encodeURIComponent(turnId)}/events`) + after, {
        credentials: 'include',
        headers: {
            Accept: 'text/event-stream',
            'X-Chat-Locale': handlers.locale || 'vi',
            ...(handlers.after && handlers.after > 0 ? { 'Last-Event-ID': String(handlers.after) } : {}),
        },
        signal: handlers.signal,
    })
    if (!response.ok || !response.body) {
        await parseResponse<never>(response)
        return
    }
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
        const blocks = buffer.split('\n\n')
        buffer = blocks.pop() || ''
        for (const block of blocks) {
            const lines = block.split('\n')
            const id = lines.find((line) => line.startsWith('id:'))?.slice(3).trim()
            const event = lines.find((line) => line.startsWith('event:'))?.slice(6).trim() as ChatV2EventName | undefined
            const dataLine = lines.find((line) => line.startsWith('data:'))?.slice(5).trim()
            if (!event || !dataLine) continue
            const data = JSON.parse(dataLine) as Record<string, unknown>
            handlers.onEvent?.({ sequence: Number(id || data.sequence || 0), event, data })
        }
    }
}

function isTerminalTurn(turn: ChatV2Turn): boolean {
    return turn.status === 'completed' || turn.status === 'failed' || turn.status === 'cancelled'
}

function isAbortError(error: unknown): boolean {
    return (error as { name?: string } | null)?.name === 'AbortError'
}

function isRetryableConnectionError(error: unknown): boolean {
    const status = (error as { status?: number } | null)?.status
    return status === undefined || status === 408 || status === 429 || status >= 500
}

function throwIfAborted(signal?: AbortSignal): void {
    if (!signal?.aborted) return
    if (signal.reason instanceof Error) throw signal.reason
    throw new DOMException('The operation was aborted.', 'AbortError')
}

async function waitForRetry(delayMs: number, signal?: AbortSignal): Promise<void> {
    throwIfAborted(signal)
    if (delayMs <= 0) return
    await new Promise<void>((resolve, reject) => {
        const timerRef: { value?: ReturnType<typeof globalThis.setTimeout> } = {}
        const onAbort = () => {
            if (timerRef.value !== undefined) globalThis.clearTimeout(timerRef.value)
            signal?.removeEventListener('abort', onAbort)
            reject(signal?.reason instanceof Error ? signal.reason : new DOMException('The operation was aborted.', 'AbortError'))
        }
        const timer = globalThis.setTimeout(() => {
            signal?.removeEventListener('abort', onAbort)
            resolve()
        }, delayMs)
        timerRef.value = timer
        signal?.addEventListener('abort', onAbort, { once: true })
        if (signal?.aborted) onAbort()
    })
}

export async function waitForChatV2Turn(
    turnId: string,
    options: WaitForChatV2TurnOptions = {},
): Promise<ChatV2Turn> {
    const retryDelays = options.retryDelaysMs?.length ? options.retryDelaysMs : DEFAULT_RETRY_DELAYS_MS
    const maxReconnectAttempts = Math.max(0, options.maxReconnectAttempts ?? retryDelays.length)
    let cursor = Math.max(0, options.after || 0)
    let reconnectAttempts = 0
    let complexPending = false
    let pendingPolls = 0

    while (true) {
        throwIfAborted(options.signal)
        try {
            if (!complexPending) await streamChatV2Events(turnId, {
                signal: options.signal,
                locale: options.locale,
                after: cursor,
                onEvent: (event) => {
                    cursor = Math.max(cursor, event.sequence)
                    options.onEvent?.(event)
                },
            })
            const turn = await getChatV2Turn(turnId, options.signal)
            if (isTerminalTurn(turn)) return turn
            complexPending = turn.capability_id === 'complex_question_answer'
            if (complexPending) {
                options.onEvent?.({ sequence: turn.sequence, event: 'meta',
                    data: { capability_id: turn.capability_id, phase: turn.status === 'queued' ? 'queued' : 'processing' } })
            }
            reconnectAttempts = 0
            // A clean SSE window can end because the server applied its
            // maximum stream duration, not because the turn completed.  Poll
            // with a small delay so reconnects do not spin in a tight loop.
            await waitForRetry(complexPending ? Math.min(5000, 500 * 2 ** pendingPolls++) : 250, options.signal)
        } catch (cause) {
            if (isAbortError(cause) || options.signal?.aborted) throw cause

            let reconciliationError: unknown = null
            try {
                const turn = await getChatV2Turn(turnId, options.signal)
                if (isTerminalTurn(turn)) return turn
            } catch (reconcileCause) {
                if (isAbortError(reconcileCause) || options.signal?.aborted) throw reconcileCause
                reconciliationError = reconcileCause
            }

            const retryable = isRetryableConnectionError(cause)
                && (reconciliationError === null || isRetryableConnectionError(reconciliationError))
            if (!retryable || reconnectAttempts >= maxReconnectAttempts) {
                throw reconciliationError || cause
            }

            const delay = retryDelays[Math.min(reconnectAttempts, retryDelays.length - 1)] || 0
            reconnectAttempts += 1
            await waitForRetry(delay, options.signal)
        }
    }
}
