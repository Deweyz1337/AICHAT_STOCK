import { API_BASE_URL } from './base'
import { apiClient } from './client'
import { parseResearchSourceJson } from './researchSourceJson'

type JsonObject = Record<string, unknown>
export type SourceState = 'ready' | 'partial' | 'empty'
export type SourceScope = { entity_ids: string[]; period_start: string; period_end: string }
export type SourceObjective = { objective_id: string; label: string; period_kind: 'year' | 'instant'; period_label: string }
export type ResearchWorkspaceContext = {
    schema_version: 'research-chat-workspace/v1'
    enabled: boolean
    source_validated: false
    model_calls: 0
    provider_required_for_report: true
    principal_id: string | null
    scope: SourceScope | null
    objectives: SourceObjective[]
    bounds: { max_objectives: 3; max_entities: 2 }
    unavailable_reason: string | null
}
export type PreparationRequest = SourceScope & {
    schema_version: 'research-preparation-request/v2'
    request_id: string
    idempotency_key: string
    objective_ids: string[]
    as_of: string
    locale: 'vi'
    timezone: 'Asia/Ho_Chi_Minh'
}
export type SourcePreparation = {
    id: string
    contentHash: string
    sourceState: SourceState
    preparedAt: string
    expiresAt: string
    renderedText: string
    request: JsonObject
    coverage: Array<{ entity: string; objective: string; state: SourceState; missing: Array<'metric' | 'excerpt'> }>
    missing: string[]
    duplicate: boolean
}
export type SourceHistory = {
    items: Array<{ preparation_id: string; question: string; as_of: string; source_state: SourceState; prepared_at: string; expired: boolean }>
    next_cursor: string | null
}
const ID = /^[a-zA-Z0-9_.:-]{1,128}$/
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const HASH = /^[0-9a-f]{64}$/
const STATES = new Set(['ready', 'partial', 'empty'])
const base = `${API_BASE_URL.replace(/\/api\/v1$/, '/api/v2')}/ai`

export class ResearchSourceError extends Error {
    readonly code: string
    readonly status: number
    constructor(code: string, status = 0) { super(code); this.code = code; this.status = status }
}
function invalid(): never { throw new ResearchSourceError('invalid_response') }
function object(value: unknown): JsonObject {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return invalid()
    return value as JsonObject
}
function text(value: unknown, max = 128): string {
    if (typeof value !== 'string' || !value || value.length > max) return invalid()
    return value
}
function strings(value: unknown, max: number, pattern?: RegExp): string[] {
    if (!Array.isArray(value) || value.length > max) return invalid()
    const result = value.map(item => text(item))
    if (new Set(result).size !== result.length || (pattern && result.some(item => !pattern.test(item)))) return invalid()
    return result
}
function date(value: unknown): string {
    const result = text(value, 10)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(result) || !Number.isFinite(Date.parse(result))
        || new Date(result).toISOString().slice(0, 10) !== result) return invalid()
    return result
}
function instant(value: unknown): string {
    const result = text(value, 40)
    if (!/(Z|[+-]\d{2}:\d{2})$/.test(result) || !Number.isFinite(Date.parse(result))) return invalid()
    return result
}
function state(value: unknown): SourceState {
    if (typeof value !== 'string' || !STATES.has(value)) return invalid()
    return value as SourceState
}
function sameMembers(left: string[], right: string[]): boolean {
    return left.length === right.length && [...left].sort().every((item, index) => item === [...right].sort()[index])
}

export function parseWorkspaceContext(raw: unknown): ResearchWorkspaceContext {
    const value = object(raw), bounds = object(value.bounds)
    if (value.schema_version !== 'research-chat-workspace/v1' || typeof value.enabled !== 'boolean'
        || value.source_validated !== false || value.model_calls !== 0 || value.provider_required_for_report !== true
        || bounds.max_objectives !== 3 || bounds.max_entities !== 2) return invalid()
    const principal = value.principal_id === null ? null : text(value.principal_id)
    const scopeValue = value.scope === null ? null : object(value.scope)
    const scope = scopeValue ? {
        entity_ids: strings(scopeValue.entity_ids, 2, ID),
        period_start: date(scopeValue.period_start), period_end: date(scopeValue.period_end),
    } : null
    if (scope && (!scope.entity_ids.length || scope.period_start > scope.period_end)) return invalid()
    if (!Array.isArray(value.objectives) || value.objectives.length > 5) return invalid()
    const objectives: SourceObjective[] = value.objectives.map(rawItem => {
        const item = object(rawItem)
        if (item.period_kind !== 'year' && item.period_kind !== 'instant') return invalid()
        const id = text(item.objective_id)
        if (!ID.test(id)) return invalid()
        return { objective_id: id, label: text(item.label, 300), period_kind: item.period_kind, period_label: text(item.period_label, 100) }
    })
    if (new Set(objectives.map(item => item.objective_id)).size !== objectives.length) return invalid()
    const reason = value.unavailable_reason === null ? null : text(value.unavailable_reason)
    if (value.enabled && (!principal || !scope || !objectives.length || reason !== null)) return invalid()
    return { schema_version: 'research-chat-workspace/v1', enabled: value.enabled,
        source_validated: false, model_calls: 0, provider_required_for_report: true,
        principal_id: principal, scope, objectives, bounds: { max_objectives: 3, max_entities: 2 }, unavailable_reason: reason }
}

export function buildPreparationRequest(context: ResearchWorkspaceContext, objectiveIds: string[], asOf: string, key: string): PreparationRequest {
    if (!context.enabled || !context.principal_id || !context.scope) throw new ResearchSourceError('research_gated')
    if (!UUID.test(key) || !objectiveIds.length || objectiveIds.length > 3 || new Set(objectiveIds).size !== objectiveIds.length
        || objectiveIds.some(id => !context.objectives.some(item => item.objective_id === id))) throw new ResearchSourceError('invalid_request')
    date(asOf)
    if (asOf < context.scope.period_end) throw new ResearchSourceError('invalid_request')
    return { schema_version: 'research-preparation-request/v2', request_id: key, idempotency_key: key,
        objective_ids: [...objectiveIds].sort(), entity_ids: [...context.scope.entity_ids].sort(), as_of: asOf,
        period_start: context.scope.period_start, period_end: context.scope.period_end, locale: 'vi', timezone: 'Asia/Ho_Chi_Minh' }
}
export function preparationIntent(request: PreparationRequest): string {
    const { request_id, idempotency_key, ...intent } = request
    void request_id; void idempotency_key
    return JSON.stringify(intent)
}
export function localResearchDate(now = new Date()): string {
    const parts = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now)
    const part = (name: string) => parts.find(item => item.type === name)?.value || ''
    return `${part('year')}-${part('month')}-${part('day')}`
}
function canonical(value: unknown): string {
    if (typeof value === 'bigint') return value.toString()
    if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`
    if (value && typeof value === 'object') return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical((value as JsonObject)[key])}`).join(',')}}`
    return JSON.stringify(value)
}

export async function parsePreparation(raw: unknown, principalId: string, expected?: PreparationRequest | string): Promise<SourcePreparation> {
    const value = object(raw), manifest = object(value.manifest), request = object(manifest.request)
    const version = value.schema_version === 'research-preparation-response/v2' ? 'v2'
        : value.schema_version === 'research-preparation-response/v1' ? 'v1' : invalid()
    const id = text(manifest.preparation_id), contentHash = text(value.content_hash)
    if (manifest.schema_version !== `research-preparation/${version}` || value.model_calls !== 0
        || typeof value.duplicate !== 'boolean' || !UUID.test(id) || !HASH.test(contentHash)) return invalid()
    if (typeof expected === 'string' && id !== expected) return invalid()
    const entities = strings(request.entity_ids, 2, ID)
    if (!entities.length || !Array.isArray(manifest.requirements) || !manifest.requirements.length || manifest.requirements.length > 12
        || !Array.isArray(manifest.evidence) || manifest.evidence.length > 128) return invalid()
    if (expected && typeof expected !== 'string') {
        if (request.schema_version !== expected.schema_version || !sameMembers(entities, expected.entity_ids)
            || !sameMembers(strings(request.objective_ids, 3, ID), expected.objective_ids)
            || request.as_of !== expected.as_of || request.period_start !== expected.period_start
            || request.period_end !== expected.period_end || request.locale !== expected.locale || request.timezone !== expected.timezone
            || request.idempotency_key !== expected.idempotency_key) return invalid()
    }
    const roots = manifest.requirements.map(rawItem => {
        const item = object(rawItem), entity = text(item.entity_id), root = text(item.obligation_id)
        if (!entities.includes(entity) || !root.startsWith(`metric:${entity}:`) && !root.startsWith(`excerpt:${entity}:`)) return invalid()
        const objective = root.slice(root.lastIndexOf(':') + 1)
        return { entity, root, objective }
    })
    if (new Set(roots.map(item => item.root)).size !== roots.length) return invalid()
    if (version === 'v2') {
        if (request.schema_version !== 'research-preparation-request/v2') return invalid()
        const objectiveIds = strings(request.objective_ids, 3, ID)
        const expectedRoots = entities.flatMap(entity => objectiveIds.flatMap(objective => [`metric:${entity}:${objective}`, `excerpt:${entity}:${objective}`]))
        if (!objectiveIds.length || !sameMembers(roots.map(item => item.root), expectedRoots)) return invalid()
    } else if (request.schema_version !== 'research-request/v1' || roots.length > 4) return invalid()
    const covered = new Set<string>(), evidenceIds = new Set<string>()
    const displayLines = ['Bộ nguồn để kiểm tra; chưa phải báo cáo nghiên cứu.', `Ngày giới hạn dữ liệu: ${date(request.as_of)}`]
    for (const rawEvidence of manifest.evidence) {
        const evidence = object(rawEvidence), observation = object(evidence.observation), reference = object(observation.reference), grant = object(evidence.grant)
        const root = text(reference.obligation_id), entity = text(reference.entity_id), evidenceId = text(reference.evidence_id)
        if (!roots.some(item => item.root === root && item.entity === entity) || evidenceIds.has(evidenceId)
            || reference.coverage !== 'exact' || grant.fixture !== false || grant.revoked !== false || grant.published !== true
            || grant.principal_id !== principalId || grant.tenant_id !== `user:${principalId}`
            || ['access', 'process', 'persist', 'raw_display', 'derived_display'].some(key => grant[key] !== true)
            || ['source_id', 'source_version', 'source_hash'].some(key => grant[key] !== reference[key])) return invalid()
        evidenceIds.add(evidenceId); covered.add(root)
        const valueText = observation.value === null ? '' : ` · Giá trị: ${text(observation.value, 100)} ${text(reference.unit, 40)}`
        displayLines.push('', `${entity}${valueText}`, text(observation.text, 8000), `Vị trí nguồn: ${text(reference.locator, 1000)}`)
    }
    const missing = strings(manifest.missing_obligations, 12)
    if (!sameMembers(missing, roots.filter(item => !covered.has(item.root)).map(item => item.root))) return invalid()
    const computed = missing.length === 0 ? 'ready' : covered.size ? 'partial' : 'empty'
    if (state(value.source_state) !== computed) return invalid()
    const preparedAt = instant(manifest.prepared_at), expiresAt = instant(manifest.expires_at)
    if (Date.parse(preparedAt) >= Date.parse(expiresAt) || Date.now() >= Date.parse(expiresAt)) throw new ResearchSourceError('source_expired')
    if (!globalThis.crypto?.subtle) throw new ResearchSourceError('integrity_unavailable')
    const hashBytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(canonical(manifest)))
    const actualHash = Array.from(new Uint8Array(hashBytes), byte => byte.toString(16).padStart(2, '0')).join('')
    if (actualHash !== contentHash) return invalid()
    if (Date.now() >= Date.parse(expiresAt)) throw new ResearchSourceError('source_expired')
    const pairs = [...new Set(roots.map(item => JSON.stringify([item.entity, item.objective])))].map(item => JSON.parse(item) as [string, string])
    return { id, contentHash, sourceState: computed, preparedAt, expiresAt, request,
        renderedText: displayLines.join('\n'), missing, duplicate: value.duplicate,
        coverage: pairs.map(([entity, objective]) => {
            const pairRoots = roots.filter(item => item.entity === entity && item.objective === objective)
            const count = pairRoots.filter(item => covered.has(item.root)).length
            return { entity, objective, state: count === pairRoots.length ? 'ready' : count ? 'partial' : 'empty',
                missing: pairRoots.filter(item => missing.includes(item.root)).map(item => item.root.startsWith('metric:') ? 'metric' : 'excerpt') }
        }) }
}
export function parseSourceHistory(raw: unknown): SourceHistory {
    const value = object(raw)
    if (value.schema_version !== 'research-preparation-history/v1' || !Array.isArray(value.items) || value.items.length > 50) return invalid()
    const items = value.items.map(rawItem => {
        const item = object(rawItem), id = text(item.preparation_id)
        if (!UUID.test(id) || typeof item.expired !== 'boolean') return invalid()
        return { preparation_id: id, question: text(item.question, 4000), as_of: date(item.as_of), source_state: state(item.source_state),
            prepared_at: instant(item.prepared_at), expired: item.expired }
    })
    const cursor = value.next_cursor === null ? null : text(value.next_cursor)
    if (cursor && !UUID.test(cursor) || new Set(items.map(item => item.preparation_id)).size !== items.length) return invalid()
    return { items, next_cursor: cursor }
}

function csrfHeader(): Record<string, string> {
    const raw = document.cookie.split(';').map(item => item.trim()).find(item => item.startsWith('csrftoken='))?.slice(10)
    if (!raw) throw new ResearchSourceError('csrf_unavailable')
    return { 'X-CSRFToken': decodeURIComponent(raw) }
}
async function request(path: string, signal: AbortSignal, body?: PreparationRequest, sessionRetried = false): Promise<unknown> {
    try {
        if (typeof location !== 'undefined' && new URL(base, location.href).origin !== location.origin) throw new ResearchSourceError('research_gated')
        const response = await apiClient.request<string>({ baseURL: '', url: `${base}${path}`, method: body ? 'POST' : 'GET', signal,
            headers: body ? csrfHeader() : {}, data: body ? JSON.stringify(body) : undefined,
            responseType: 'text', transformResponse: [data => data] })
        if (typeof response.data !== 'string' || response.data.length > 1_048_576) return invalid()
        return parseResearchSourceJson(response.data)
    } catch (error) {
        if (signal.aborted || error instanceof ResearchSourceError) throw error
        const response = (error as { response?: { status: number; data: unknown } }).response
        let code = 'dependency_error'
        try {
            const parsed = typeof response?.data === 'string' ? JSON.parse(response.data) : response?.data
            const data = object(parsed)
            const candidate = data.error_code ?? (data.error && object(data.error).code)
            if (typeof candidate === 'string' && /^[a-z0-9_]{1,64}$/.test(candidate)) code = candidate
        } catch { /* Preserve a bounded, generic error. */ }
        if (response?.status === 403 && code === 'api_session_required' && !sessionRetried) {
            await apiClient.get(`${API_BASE_URL}/core/health/`, { baseURL: '', signal, responseType: 'text', transformResponse: [data => data] })
            return request(path, signal, body, true)
        }
        throw new ResearchSourceError(code, response?.status || 0)
    }
}
export async function getResearchWorkspace(signal: AbortSignal): Promise<ResearchWorkspaceContext> {
    return parseWorkspaceContext(await request('/chat/research-workspace', signal))
}
export async function saveSourcePreparation(context: ResearchWorkspaceContext, payload: PreparationRequest, signal: AbortSignal): Promise<SourcePreparation> {
    if (!context.principal_id) throw new ResearchSourceError('authentication_required')
    return parsePreparation(await request('/research-preparations', signal, payload), context.principal_id, payload)
}
export async function openSourcePreparation(context: ResearchWorkspaceContext, id: string, signal: AbortSignal): Promise<SourcePreparation> {
    if (!UUID.test(id) || !context.principal_id) throw new ResearchSourceError('invalid_request')
    return parsePreparation(await request(`/research-preparations/${id}`, signal), context.principal_id, id)
}
export async function listSourcePreparations(signal: AbortSignal, cursor?: string): Promise<SourceHistory> {
    if (cursor && !UUID.test(cursor)) throw new ResearchSourceError('invalid_request')
    return parseSourceHistory(await request(`/research-preparations?limit=20${cursor ? `&before=${cursor}` : ''}`, signal))
}
