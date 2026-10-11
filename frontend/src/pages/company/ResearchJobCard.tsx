import { useCallback, useEffect, useRef, useState } from 'react'

type ResearchRequest = {
    question: string
    entity_ids: string[]
    as_of: string
    period_start: string
    period_end: string
}

type Props = {
    principalId: string
    csrfToken: string
    request: ResearchRequest
}

type SemanticRequest = {
    schema_version: 'research-request/v1'
    question: string
    entity_ids: string[]
    as_of: string
    period_start: string
    period_end: string
    answer_kind: 'factual_memo'
    horizon_months: null
    locale: 'vi'
    timezone: 'Asia/Ho_Chi_Minh'
}

type TransportRequest = SemanticRequest & {
    request_id: string
    idempotency_key: string
}

type RunState = 'accepted' | 'budget_reserved' | 'queued' | 'running' | 'validating'
    | 'publishing' | 'completed' | 'failed' | 'cancelled' | 'expired'

type RunSnapshot = {
    schema_version: 'research-run/v1'
    run_id: string
    request_hash: string
    plan_version: number
    state: RunState
    cancellation_epoch: number
    cancel_requested: boolean
    answer_state: 'full' | 'partial' | 'insufficient' | null
}

type JobStatus = {
    job: RunSnapshot
    sequence: number
    latest_sequence: number
    has_more: boolean
    error_code: string | null
    events: Array<{ sequence: number; event_type: string; payload: Record<string, unknown> }>
}

type PendingRecord = {
    schema_version: 'r4-pending-research/v1'
    principal_id: string
    fingerprint: string
    intent_json: string
    transport_body: string
}

type ActiveRecord = {
    schema_version: 'r4-active-research/v1'
    principal_id: string
    fingerprint: string
    intent_json: string
    job_id: string
}

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const HASH_PATTERN = /^[0-9a-f]{64}$/
const ERROR_CODE_PATTERN = /^[a-z0-9_]{1,64}$/
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/
const MAX_RESPONSE_CHARS = 524_288
const MAX_RENDERED_CHARS = 262_144
const MAX_ACTIVE_RECORD_CHARS = 65_536
const COMPLETED_RECHECK_MS = 60_000
const terminal = new Set<RunState>(['completed', 'failed', 'cancelled', 'expired'])
const states = new Set<RunState>([
    'accepted', 'budget_reserved', 'queued', 'running', 'validating', 'publishing',
    'completed', 'failed', 'cancelled', 'expired',
])

const labels: Record<RunState, string> = {
    accepted: 'Đã tiếp nhận', budget_reserved: 'Đang giữ hạn mức', queued: 'Đang chờ',
    running: 'Đang nghiên cứu', validating: 'Đang kiểm chứng',
    publishing: 'Đang lưu báo cáo', completed: 'Đã hoàn tất',
    failed: 'Không hoàn tất', cancelled: 'Đã hủy', expired: 'Hết thời hạn',
}

class ResearchApiError extends Error {
    readonly status: number
    readonly code: string | null

    constructor(status: number, code: string | null) {
        super(code ? `Research API returned ${code}` : `Research API returned HTTP ${status}`)
        this.name = 'ResearchApiError'
        this.status = status
        this.code = code
    }
}

function record(value: unknown): Record<string, unknown> | null {
    if (value === null || typeof value !== 'object' || Array.isArray(value)) return null
    if (Object.getPrototypeOf(value) !== Object.prototype) return null
    return value as Record<string, unknown>
}

function hasExactKeys(value: Record<string, unknown>, expected: readonly string[]): boolean {
    const actual = Object.keys(value).sort()
    const wanted = [...expected].sort()
    return actual.length === wanted.length && actual.every((key, index) => key === wanted[index])
}

function boundedString(value: unknown, maximum: number): value is string {
    return typeof value === 'string' && value.length > 0 && value.length <= maximum
}

function validErrorCode(value: unknown): value is string {
    return typeof value === 'string' && ERROR_CODE_PATTERN.test(value)
}

function semanticRequest(request: ResearchRequest): SemanticRequest {
    return {
        schema_version: 'research-request/v1',
        question: request.question,
        entity_ids: [...request.entity_ids].sort(),
        as_of: request.as_of,
        period_start: request.period_start,
        period_end: request.period_end,
        answer_kind: 'factual_memo',
        horizon_months: null,
        locale: 'vi',
        timezone: 'Asia/Ho_Chi_Minh',
    }
}

function semanticJson(request: ResearchRequest): string {
    return JSON.stringify(semanticRequest(request))
}

async function fingerprintIntent(intentJson: string): Promise<string> {
    if (!globalThis.crypto?.subtle) throw new Error('Secure request storage is unavailable')
    const digest = await globalThis.crypto.subtle.digest(
        'SHA-256', new TextEncoder().encode(intentJson),
    )
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

function ownerStoragePrefix(principalId: string): string {
    return `r4-research:v2:${encodeURIComponent(principalId)}:`
}

function storageKeys(principalId: string, fingerprint: string) {
    const prefix = ownerStoragePrefix(principalId)
    return {
        active: `${prefix}active:${fingerprint}`,
        pending: `${prefix}pending:${fingerprint}`,
    }
}

function removeStorageKey(key: string): void {
    try { localStorage.removeItem(key) } catch { /* Storage may be unavailable. */ }
}

function clearOwnerStorage(principalId: string): void {
    try {
        const prefix = ownerStoragePrefix(principalId)
        const owned: string[] = []
        for (let index = 0; index < localStorage.length && index < 10_000; index += 1) {
            const key = localStorage.key(index)
            if (key?.startsWith(prefix)) owned.push(key)
        }
        for (const key of owned) localStorage.removeItem(key)
        // Remove the unversioned key used by the old mounted card as well.
        localStorage.removeItem(`r4-research-job:${principalId}`)
    } catch { /* Storage may be unavailable. */ }
}

function invalidStoredRecord(key: string): null {
    removeStorageKey(key)
    return null
}

function readPendingRecord(
    key: string,
    principalId: string,
    fingerprint: string,
    intentJson: string,
    request: ResearchRequest,
): PendingRecord | null {
    try {
        const serialized = localStorage.getItem(key)
        if (serialized === null) return null
        if (serialized.length > 65_536) return invalidStoredRecord(key)
        const value = record(JSON.parse(serialized))
        if (!value || !hasExactKeys(value, [
            'schema_version', 'principal_id', 'fingerprint', 'intent_json', 'transport_body',
        ]) || value.schema_version !== 'r4-pending-research/v1'
            || value.principal_id !== principalId || value.fingerprint !== fingerprint
            || value.intent_json !== intentJson || !boundedString(value.transport_body, 32_768)) {
            return invalidStoredRecord(key)
        }
        const body = record(JSON.parse(value.transport_body))
        const id = body?.request_id
        const semantic = semanticRequest(request)
        if (!body || !hasExactKeys(body, [
            'schema_version', 'request_id', 'idempotency_key', 'question', 'entity_ids',
            'as_of', 'period_start', 'period_end', 'answer_kind', 'horizon_months', 'locale', 'timezone',
        ]) || body.schema_version !== semantic.schema_version
            || typeof id !== 'string' || !UUID_PATTERN.test(id)
            || body.idempotency_key !== id || body.question !== semantic.question
            || JSON.stringify(body.entity_ids) !== JSON.stringify(semantic.entity_ids)
            || body.as_of !== semantic.as_of || body.period_start !== semantic.period_start
            || body.period_end !== semantic.period_end || body.answer_kind !== semantic.answer_kind
            || body.horizon_months !== null || body.locale !== semantic.locale
            || body.timezone !== semantic.timezone || JSON.stringify(body) !== value.transport_body) {
            return invalidStoredRecord(key)
        }
        return value as PendingRecord
    } catch {
        return invalidStoredRecord(key)
    }
}

function readActiveRecord(
    key: string,
    principalId: string,
    fingerprint: string,
    intentJson: string,
): ActiveRecord | null {
    try {
        const serialized = localStorage.getItem(key)
        if (serialized === null) return null
        if (serialized.length > MAX_ACTIVE_RECORD_CHARS) return invalidStoredRecord(key)
        const value = record(JSON.parse(serialized))
        if (!value || !hasExactKeys(value, [
            'schema_version', 'principal_id', 'fingerprint', 'intent_json', 'job_id',
        ]) || value.schema_version !== 'r4-active-research/v1'
            || value.principal_id !== principalId || value.fingerprint !== fingerprint
            || value.intent_json !== intentJson || typeof value.job_id !== 'string'
            || !UUID_PATTERN.test(value.job_id)) {
            return invalidStoredRecord(key)
        }
        return value as ActiveRecord
    } catch {
        return invalidStoredRecord(key)
    }
}

function createTransportBody(request: ResearchRequest, id: string): string {
    return JSON.stringify({
        schema_version: 'research-request/v1',
        request_id: id,
        idempotency_key: id,
        question: request.question,
        entity_ids: [...request.entity_ids].sort(),
        as_of: request.as_of,
        period_start: request.period_start,
        period_end: request.period_end,
        answer_kind: 'factual_memo',
        horizon_months: null,
        locale: 'vi',
        timezone: 'Asia/Ho_Chi_Minh',
    } satisfies TransportRequest)
}

function errorCodeFromBody(value: unknown): string | null {
    const payload = record(value)
    return payload && validErrorCode(payload.error_code) ? payload.error_code : null
}

async function apiRequest(path: string, init: RequestInit, signal: AbortSignal): Promise<unknown> {
    const response = await fetch(path, {
        ...init,
        signal,
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', ...(init.headers || {}) },
    })
    let text: string
    try {
        text = await response.text()
    } catch {
        throw new ResearchApiError(response.status, null)
    }
    if (text.length > MAX_RESPONSE_CHARS || new TextEncoder().encode(text).byteLength > MAX_RESPONSE_CHARS) {
        throw new ResearchApiError(response.status, null)
    }
    let data: unknown = null
    if (text.length > 0) {
        try { data = JSON.parse(text) } catch {
            throw new ResearchApiError(response.status, null)
        }
    }
    if (!response.ok) throw new ResearchApiError(response.status, errorCodeFromBody(data))
    if (text.length === 0) throw new ResearchApiError(response.status, 'invalid_response')
    return data
}

function invalidResponse(): never {
    throw new ResearchApiError(200, 'invalid_response')
}

function validateCapabilities(value: unknown): {
    enabled: boolean; live_enabled: boolean; fixture_only: boolean; unavailable_reason: string | null
} {
    const data = record(value)
    if (!data || !hasExactKeys(data, [
        'schema_version', 'enabled', 'fixture_only', 'live_enabled',
        'preparation_enabled', 'unavailable_reason',
    ]) || data.schema_version !== 'research-capabilities/v1'
        || typeof data.enabled !== 'boolean' || typeof data.fixture_only !== 'boolean'
        || typeof data.live_enabled !== 'boolean' || typeof data.preparation_enabled !== 'boolean'
        || !(data.unavailable_reason === null || validErrorCode(data.unavailable_reason))) {
        return invalidResponse()
    }
    return {
        enabled: data.enabled,
        live_enabled: data.live_enabled,
        fixture_only: data.fixture_only,
        unavailable_reason: data.unavailable_reason,
    }
}

function validateAdmission(value: unknown): { job_id: string } {
    const data = record(value)
    const estimate = data && record(data.estimate)
    const reserved = estimate?.reserved_allowance
    if (!data || !hasExactKeys(data, [
        'schema_version', 'job_id', 'state', 'duplicate', 'fixture', 'estimate',
    ]) || data.schema_version !== 'research-admission/v1'
        || typeof data.job_id !== 'string' || !UUID_PATTERN.test(data.job_id)
        || typeof data.state !== 'string' || !states.has(data.state as RunState)
        || typeof data.duplicate !== 'boolean' || typeof data.fixture !== 'boolean'
        || !estimate || !hasExactKeys(estimate, ['currency', 'reserved_allowance', 'eta_seconds'])
        || estimate.currency !== 'internal_credit'
        || !(typeof reserved === 'string' && /^\d+(?:\.\d{1,6})?$/.test(reserved) && reserved.length <= 32)
        && !(typeof reserved === 'number' && Number.isFinite(reserved) && reserved >= 0)
        || !(estimate.eta_seconds === null
            || (Number.isSafeInteger(estimate.eta_seconds) && (estimate.eta_seconds as number) >= 0))) {
        return invalidResponse()
    }
    return { job_id: data.job_id }
}

function validateRunSnapshot(value: unknown, expectedJobId: string): RunSnapshot {
    const data = record(value)
    if (!data || !hasExactKeys(data, [
        'schema_version', 'run_id', 'request_hash', 'plan_version', 'state',
        'cancellation_epoch', 'cancel_requested', 'answer_state',
    ]) || data.schema_version !== 'research-run/v1' || data.run_id !== expectedJobId
        || typeof data.run_id !== 'string' || !UUID_PATTERN.test(data.run_id)
        || typeof data.request_hash !== 'string' || !HASH_PATTERN.test(data.request_hash)
        || !Number.isSafeInteger(data.plan_version) || (data.plan_version as number) < 1
        || typeof data.state !== 'string' || !states.has(data.state as RunState)
        || !Number.isSafeInteger(data.cancellation_epoch) || (data.cancellation_epoch as number) < 0
        || typeof data.cancel_requested !== 'boolean'
        || !(data.answer_state === null || data.answer_state === 'full'
            || data.answer_state === 'partial' || data.answer_state === 'insufficient')
        || ((data.state === 'completed') !== (data.answer_state !== null))) {
        return invalidResponse()
    }
    return data as unknown as RunSnapshot
}

function validateStatus(value: unknown, jobId: string, after: number): JobStatus {
    const data = record(value)
    if (!data || !hasExactKeys(data, [
        'schema_version', 'job', 'sequence', 'latest_sequence', 'has_more', 'error_code', 'events',
    ]) || data.schema_version !== 'research-status/v1') return invalidResponse()
    validateRunSnapshot(data.job, jobId)
    if (typeof data.sequence !== 'number' || !Number.isSafeInteger(data.sequence) || data.sequence < after
        || typeof data.latest_sequence !== 'number' || !Number.isSafeInteger(data.latest_sequence)
        || (data.latest_sequence as number) < (data.sequence as number)
        || typeof data.has_more !== 'boolean'
        || !(data.error_code === null || data.error_code === '' || validErrorCode(data.error_code))
        || !Array.isArray(data.events) || data.events.length > 128) return invalidResponse()
    let previous = after
    for (const rawEvent of data.events) {
        const event = record(rawEvent)
        if (!event || !hasExactKeys(event, ['sequence', 'event_type', 'payload'])
            || !Number.isSafeInteger(event.sequence) || (event.sequence as number) <= previous
            || typeof event.event_type !== 'string' || !boundedString(event.event_type, 64)
            || !record(event.payload)) return invalidResponse()
        previous = event.sequence as number
    }
    if ((data.events.length === 0 && data.sequence !== after)
        || (data.events.length > 0 && data.sequence !== previous)
        || (data.has_more && (data.events.length === 0 || data.sequence >= data.latest_sequence))
        || (!data.has_more && data.sequence !== data.latest_sequence)) return invalidResponse()
    return data as unknown as JobStatus
}

function validateArtifact(value: unknown, jobId: string): string {
    const data = record(value)
    const manifest = data && record(data.manifest)
    const arrayBounded = (candidate: unknown, maximum: number): candidate is unknown[] =>
        Array.isArray(candidate) && candidate.length <= maximum
    if (!data || !hasExactKeys(data, ['manifest', 'content_hash', 'rendered_text'])
        || typeof data.content_hash !== 'string' || !HASH_PATTERN.test(data.content_hash)
        || !boundedString(data.rendered_text, MAX_RENDERED_CHARS)
        || !manifest || !hasExactKeys(manifest, [
            'schema_version', 'run_id', 'request_hash', 'plan_version', 'as_of', 'answer_state',
            'findings', 'evidence', 'missing_obligations', 'limitations', 'model_version',
            'fixture', 'policy_version', 'validator_version',
        ]) || manifest.schema_version !== 'research-artifact/v1'
        || manifest.run_id !== jobId || typeof manifest.run_id !== 'string' || !UUID_PATTERN.test(manifest.run_id)
        || typeof manifest.request_hash !== 'string' || !HASH_PATTERN.test(manifest.request_hash)
        || !Number.isSafeInteger(manifest.plan_version) || (manifest.plan_version as number) < 1
        || typeof manifest.as_of !== 'string' || !DATE_PATTERN.test(manifest.as_of)
        || !(manifest.answer_state === 'full' || manifest.answer_state === 'partial'
            || manifest.answer_state === 'insufficient')
        || !arrayBounded(manifest.findings, 128) || !arrayBounded(manifest.evidence, 128)
        || !arrayBounded(manifest.missing_obligations, 16) || !arrayBounded(manifest.limitations, 16)
        || !manifest.missing_obligations.every(item => boundedString(item, 128))
        || !manifest.limitations.every(item => boundedString(item, 512))
        || typeof manifest.model_version !== 'string' || !boundedString(manifest.model_version, 128)
        || typeof manifest.fixture !== 'boolean'
        || !boundedString(manifest.policy_version, 128)
        || !boundedString(manifest.validator_version, 128)) return invalidResponse()
    return data.rendered_text
}

function isDefinitiveDenial(error: unknown): error is ResearchApiError {
    if (!(error instanceof ResearchApiError)) return false
    return [401, 403, 404, 410].includes(error.status)
        || ['source_changed', 'source_expired', 'source_forbidden', 'authorization_changed'].includes(error.code || '')
}

function messageFor(error: unknown): string {
    if (error instanceof ResearchApiError && error.code === 'provider_quota_exhausted') {
        return 'Mô hình tạm hết hạn mức.'
    }
    if (error instanceof ResearchApiError && error.code === 'provider_deferred') {
        return 'Nghiên cứu hiện chưa được bật; yêu cầu đang chờ được giữ để thử lại thủ công.'
    }
    if (error instanceof ResearchApiError && error.code === 'invalid_response') {
        return 'Phản hồi không đúng định dạng. Yêu cầu đang được giữ để có thể thử lại.'
    }
    return 'Chưa kết nối được. Yêu cầu đang được giữ; bạn có thể thử lại bằng nút bên dưới.'
}

function buildIntentStorageRecord(
    principalId: string,
    fingerprint: string,
    intentJson: string,
    transportBody: string,
): PendingRecord {
    return {
        schema_version: 'r4-pending-research/v1',
        principal_id: principalId,
        fingerprint,
        intent_json: intentJson,
        transport_body: transportBody,
    }
}

export function ResearchJobCard(props: Props) {
    const intentKey = semanticJson(props.request)
    return <OwnedResearchJobCard key={`${props.principalId}:${intentKey}`} {...props} intentKey={intentKey} />
}

type OwnedProps = Props & { intentKey: string }

function OwnedResearchJobCard({ principalId, csrfToken, request, intentKey }: OwnedProps) {
    const [jobId, setJobId] = useState<string | null>(null)
    const jobIdRef = useRef<string | null>(null)
    const [status, setStatus] = useState<JobStatus | null>(null)
    const [report, setReport] = useState('')
    const [available, setAvailable] = useState(false)
    const [message, setMessage] = useState('Đang kiểm tra khả dụng…')
    const [busy, setBusy] = useState(false)
    const [hasPendingAdmission, setHasPendingAdmission] = useState(false)
    const [intentHydrated, setIntentHydrated] = useState(false)
    const [refreshNonce, setRefreshNonce] = useState(0)
    const intentHydratedRef = useRef(false)
    const generationRef = useRef(1)
    const mountedRef = useRef(true)
    const controllersRef = useRef(new Set<AbortController>())
    const timersRef = useRef(new Set<ReturnType<typeof setTimeout>>())
    const cursorRef = useRef<{ jobId: string | null; sequence: number }>({ jobId: null, sequence: 0 })

    const setCurrentJobId = useCallback((nextJobId: string | null) => {
        jobIdRef.current = nextJobId
        setJobId(nextJobId)
    }, [])

    const attachActiveRecord = useCallback((active: ActiveRecord, pendingKey: string) => {
        removeStorageKey(pendingKey)
        setHasPendingAdmission(false)
        setStatus(null)
        setReport('')
        setCurrentJobId(active.job_id)
        setMessage('Đã khôi phục yêu cầu nghiên cứu đã tiếp nhận.')
    }, [setCurrentJobId])

    const isCurrent = useCallback((generation: number) =>
        mountedRef.current && generationRef.current === generation, [])

    const abortAllWork = useCallback(() => {
        for (const controller of controllersRef.current) controller.abort()
        controllersRef.current.clear()
        for (const timer of timersRef.current) clearTimeout(timer)
        timersRef.current.clear()
    }, [])

    const createController = useCallback(() => {
        const controller = new AbortController()
        controllersRef.current.add(controller)
        return controller
    }, [])

    const releaseController = useCallback((controller: AbortController) => {
        controllersRef.current.delete(controller)
    }, [])

    const schedule = useCallback((callback: () => void, delay: number) => {
        const timer = setTimeout(() => {
            timersRef.current.delete(timer)
            callback()
        }, delay)
        timersRef.current.add(timer)
        return timer
    }, [])

    const clearTimer = useCallback((timer: ReturnType<typeof setTimeout> | undefined) => {
        if (timer === undefined) return
        clearTimeout(timer)
        timersRef.current.delete(timer)
    }, [])

    const invalidateOwnerState = useCallback((denialMessage: string) => {
        generationRef.current += 1
        abortAllWork()
        clearOwnerStorage(principalId)
        setAvailable(false)
        setCurrentJobId(null)
        setStatus(null)
        setReport('')
        setHasPendingAdmission(false)
        setBusy(false)
        setMessage(denialMessage)
    }, [abortAllWork, principalId, setCurrentJobId])

    const handleApiError = useCallback((error: unknown) => {
        if (!isDefinitiveDenial(error)) return false
        invalidateOwnerState('Quyền truy cập hoặc nguồn dữ liệu đã thay đổi. Báo cáo và yêu cầu cũ đã được xóa.')
        return true
    }, [invalidateOwnerState])

    useEffect(() => {
        mountedRef.current = true
        return () => {
            mountedRef.current = false
            generationRef.current += 1
            abortAllWork()
        }
    }, [abortAllWork])

    useEffect(() => {
        const generation = generationRef.current
        const controller = createController()
        void (async () => {
            try {
                const raw = await apiRequest('/api/v2/ai/research-capabilities', {}, controller.signal)
                const capabilities = validateCapabilities(raw)
                if (!isCurrent(generation) || controller.signal.aborted) return
                const enabled = capabilities.enabled && capabilities.live_enabled && !capabilities.fixture_only
                setAvailable(enabled)
                setMessage(capabilities.unavailable_reason === 'provider_quota_exhausted'
                    ? 'Mô hình tạm hết hạn mức; nghiên cứu trước đó vẫn được lưu.'
                    : enabled ? 'Nghiên cứu dữ kiện từ nguồn đã được kiểm chứng.' : 'Nghiên cứu chưa sẵn sàng.')
            } catch (error) {
                if (!isCurrent(generation) || controller.signal.aborted) return
                if (!handleApiError(error)) setMessage('Nghiên cứu chưa sẵn sàng.')
            } finally {
                releaseController(controller)
            }
        })()
        return () => {
            controller.abort()
            releaseController(controller)
        }
    }, [createController, csrfToken, handleApiError, isCurrent, releaseController])

    useEffect(() => {
        let cancelled = false
        const generation = generationRef.current
        intentHydratedRef.current = false
        setIntentHydrated(false)
        void fingerprintIntent(intentKey).then(fingerprint => {
            if (cancelled || !isCurrent(generation)) return
            const keys = storageKeys(principalId, fingerprint)
            const active = readActiveRecord(keys.active, principalId, fingerprint, intentKey)
            const pending = readPendingRecord(keys.pending, principalId, fingerprint, intentKey, request)
            setHasPendingAdmission(Boolean(pending))
            if (active) {
                attachActiveRecord(active, keys.pending)
            }
            intentHydratedRef.current = true
            setIntentHydrated(true)
        }).catch(() => {
            if (!cancelled && isCurrent(generation)) {
                setMessage('Không thể lưu yêu cầu an toàn trên thiết bị này.')
            }
        })
        return () => { cancelled = true }
    }, [attachActiveRecord, intentKey, isCurrent, principalId, request])

    useEffect(() => {
        if (!jobId) return
        const generation = generationRef.current
        if (cursorRef.current.jobId !== jobId) cursorRef.current = { jobId, sequence: 0 }
        const controller = createController()
        let timer: ReturnType<typeof setTimeout> | undefined
        const path = `/api/v2/ai/research-jobs/${encodeURIComponent(jobId)}`

        const poll = async () => {
            try {
                let next: JobStatus
                do {
                    const after = cursorRef.current.sequence
                    const raw = await apiRequest(`${path}?after=${after}`, {}, controller.signal)
                    if (!isCurrent(generation) || controller.signal.aborted) return
                    next = validateStatus(raw, jobId, after)
                    cursorRef.current = { jobId, sequence: next.sequence }
                } while (next.has_more)
                if (!isCurrent(generation) || controller.signal.aborted) return
                setStatus(next)
                if (next.job.state === 'completed') return
                if (!terminal.has(next.job.state)) {
                    timer = schedule(() => {
                        timer = undefined
                        void poll()
                    }, 2000)
                }
            } catch (error) {
                if (!isCurrent(generation) || controller.signal.aborted) return
                if (handleApiError(error)) return
                setMessage('Chưa lấy được trạng thái. Hệ thống sẽ thử lại.')
                timer = schedule(() => {
                    timer = undefined
                    void poll()
                }, 5000)
            }
        }
        void poll()
        return () => {
            controller.abort()
            releaseController(controller)
            clearTimer(timer)
        }
    }, [clearTimer, createController, csrfToken, handleApiError, isCurrent, jobId, refreshNonce, releaseController, schedule])

    useEffect(() => {
        if (!jobId || status?.job.state !== 'completed') return
        const generation = generationRef.current
        const controller = createController()
        let active = true
        let inFlight = false
        let timer: ReturnType<typeof setTimeout> | undefined
        const path = `/api/v2/ai/research-jobs/${encodeURIComponent(jobId)}/artifact`

        const refreshArtifact = async () => {
            if (inFlight || !active || !isCurrent(generation) || controller.signal.aborted) return
            inFlight = true
            try {
                const raw = await apiRequest(path, {}, controller.signal)
                if (!active || !isCurrent(generation) || controller.signal.aborted) return
                const rendered = validateArtifact(raw, jobId)
                setReport(rendered)
                setMessage('Quyền xem báo cáo được kiểm tra lại mỗi phút và khi quay lại tab hoặc có kết nối.')
            } catch (error) {
                if (!active || !isCurrent(generation) || controller.signal.aborted) return
                if (!handleApiError(error)) {
                    setMessage('Chưa kiểm tra lại được quyền xem báo cáo; sẽ thử lại theo lịch.')
                }
            } finally {
                inFlight = false
                if (active && isCurrent(generation) && !controller.signal.aborted) scheduleNext()
            }
        }

        const scheduleNext = () => {
            if (!active || !isCurrent(generation) || controller.signal.aborted || timer !== undefined) return
            timer = schedule(() => {
                timer = undefined
                void refreshArtifact()
            }, COMPLETED_RECHECK_MS)
        }
        const onFocus = () => { void refreshArtifact() }
        const onOnline = () => { void refreshArtifact() }
        const onVisibility = () => {
            if (document.visibilityState === 'visible') void refreshArtifact()
        }
        void refreshArtifact()
        scheduleNext()
        window.addEventListener('focus', onFocus)
        window.addEventListener('online', onOnline)
        document.addEventListener('visibilitychange', onVisibility)
        return () => {
            active = false
            controller.abort()
            releaseController(controller)
            clearTimer(timer)
            window.removeEventListener('focus', onFocus)
            window.removeEventListener('online', onOnline)
            document.removeEventListener('visibilitychange', onVisibility)
        }
    }, [clearTimer, createController, csrfToken, handleApiError, isCurrent, jobId, refreshNonce, releaseController, schedule, status?.job.state])

    async function start() {
        if (!available || !intentHydrated || !intentHydratedRef.current || busy || jobIdRef.current) return
        const generation = generationRef.current
        setBusy(true)
        let controller: AbortController | undefined
        let currentPendingKey: string | undefined
        try {
            const fingerprint = await fingerprintIntent(intentKey)
            if (!isCurrent(generation) || !intentHydratedRef.current || jobIdRef.current) return
            const keys = storageKeys(principalId, fingerprint)
            const activeBeforePrepare = readActiveRecord(keys.active, principalId, fingerprint, intentKey)
            if (activeBeforePrepare) {
                attachActiveRecord(activeBeforePrepare, keys.pending)
                return
            }
            currentPendingKey = keys.pending
            let pending = readPendingRecord(keys.pending, principalId, fingerprint, intentKey, request)
            if (!pending) {
                const id = globalThis.crypto.randomUUID()
                const body = createTransportBody(request, id)
                pending = buildIntentStorageRecord(principalId, fingerprint, intentKey, body)
                // Persist the exact body and idempotency key before any POST.
                localStorage.setItem(keys.pending, JSON.stringify(pending))
            }
            // Re-read durable and in-memory identity after the async fingerprint
            // boundary and immediately before the POST. A cached job must not be
            // replaced by a second admission for the same intent.
            const activeBeforePost = readActiveRecord(keys.active, principalId, fingerprint, intentKey)
            if (activeBeforePost) {
                attachActiveRecord(activeBeforePost, keys.pending)
                return
            }
            if (jobIdRef.current) return
            setHasPendingAdmission(true)
            controller = createController()
            const raw = await apiRequest('/api/v2/ai/research-jobs', {
                method: 'POST',
                body: pending.transport_body,
                headers: { 'X-CSRFToken': csrfToken },
            }, controller.signal)
            if (!isCurrent(generation) || controller.signal.aborted) return
            const admission = validateAdmission(raw)
            const active: ActiveRecord = {
                schema_version: 'r4-active-research/v1',
                principal_id: principalId,
                fingerprint,
                intent_json: intentKey,
                job_id: admission.job_id,
            }
            try {
                const serializedActive = JSON.stringify(active)
                if (serializedActive.length > MAX_ACTIVE_RECORD_CHARS) {
                    throw new Error('Active record exceeds its validated storage bound')
                }
                localStorage.setItem(keys.active, serializedActive)
                const storedActive = readActiveRecord(keys.active, principalId, fingerprint, intentKey)
                if (!storedActive || storedActive.job_id !== admission.job_id) {
                    throw new Error('Active record could not be verified after storage')
                }
                removeStorageKey(keys.pending)
                setHasPendingAdmission(false)
            } catch {
                // Keep the exact pending POST so a reload can safely retry it.
                setHasPendingAdmission(true)
            }
            setStatus(null)
            setReport('')
            setCurrentJobId(admission.job_id)
            setMessage('Đã tiếp nhận yêu cầu nghiên cứu.')
        } catch (error) {
            if (!isCurrent(generation)) return
            if (handleApiError(error)) return
            if (error instanceof ResearchApiError && [400, 422].includes(error.status)) {
                if (currentPendingKey) removeStorageKey(currentPendingKey)
                setHasPendingAdmission(false)
                setMessage('Yêu cầu không hợp lệ; hãy kiểm tra dữ liệu rồi thử lại.')
            } else {
                setMessage(messageFor(error))
            }
        } finally {
            if (controller) releaseController(controller)
            if (isCurrent(generation)) setBusy(false)
        }
    }

    async function cancel() {
        if (!jobId || busy) return
        const currentJobId = jobId
        const generation = generationRef.current
        const controller = createController()
        setBusy(true)
        try {
            const raw = await apiRequest(
                `/api/v2/ai/research-jobs/${encodeURIComponent(currentJobId)}/cancel`,
                { method: 'POST', headers: { 'X-CSRFToken': csrfToken } }, controller.signal,
            )
            if (!isCurrent(generation) || controller.signal.aborted || jobId !== currentJobId) return
            const authoritative = validateRunSnapshot(raw, currentJobId)
            setStatus(previous => previous ? { ...previous, job: authoritative } : previous)
            setMessage('Đã đối chiếu phản hồi hủy; đang làm mới trạng thái máy chủ.')
            setRefreshNonce(value => value + 1)
        } catch (error) {
            if (!isCurrent(generation) || controller.signal.aborted) return
            if (!handleApiError(error)) {
                setMessage('Chưa xác nhận được yêu cầu hủy. Trạng thái nghiên cứu vẫn được lưu.')
            }
        } finally {
            releaseController(controller)
            if (isCurrent(generation)) setBusy(false)
        }
    }

    return <section aria-label="Nghiên cứu" className="rounded-lg border border-white/10 p-3 text-sm">
        <p>{message}</p>
        {hasPendingAdmission && !jobId && <p role="status">Có yêu cầu chưa nhận được xác nhận. Thử lại sẽ dùng nguyên khóa và nội dung đã lưu.</p>}
        {status && <p role="status">{status.job.cancel_requested && !terminal.has(status.job.state)
            ? 'Đã yêu cầu hủy; đang đối soát.' : labels[status.job.state]}</p>}
        <div className="mt-2 flex gap-2">
            <button type="button" disabled={!available || !intentHydrated || busy || Boolean(jobId)} onClick={() => void start()}>
                {hasPendingAdmission ? 'Thử lại yêu cầu đang chờ' : 'Tạo báo cáo nghiên cứu'}
            </button>
            <button type="button" disabled={busy || !status || terminal.has(status.job.state) || status.job.cancel_requested}
                onClick={() => void cancel()}>Yêu cầu hủy</button>
        </div>
        {report && <pre className="mt-3 whitespace-pre-wrap break-words font-sans">{report}</pre>}
    </section>
}
