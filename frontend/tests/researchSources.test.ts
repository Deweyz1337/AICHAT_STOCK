import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { apiClient } from '../src/lib/api/client'
import { useAuthStore } from '../src/lib/store/authStore'
import { parseResearchSourceJson } from '../src/lib/api/researchSourceJson'
import {
    buildPreparationRequest, getResearchWorkspace, parsePreparation, parseSourceHistory,
    parseWorkspaceContext, preparationIntent, saveSourcePreparation, localResearchDate,
} from '../src/lib/api/researchSources'

const contextWire = {
    schema_version: 'research-chat-workspace/v1', enabled: true, source_validated: false,
    model_calls: 0, provider_required_for_report: true, principal_id: '7',
    scope: { entity_ids: ['org:SSI', 'org:AAA'], period_start: '2025-01-01', period_end: '2025-12-31' },
    objectives: [{ objective_id: 'total_assets', label: 'Tổng tài sản', period_kind: 'instant', period_label: 'Số dư cuối năm' }],
    bounds: { max_objectives: 3, max_entities: 2 }, unavailable_reason: null,
}
const context = parseWorkspaceContext(contextWire)
const key = 'ad048192-83e7-4bb3-8704-fbfb5b83cb43'
const payload = buildPreparationRequest(context, ['total_assets'], '2026-10-13', key)
assert.throws(() => parseWorkspaceContext({ ...contextWire, model_calls: 1 }))
assert.throws(() => parseWorkspaceContext({ ...contextWire, principal_id: null }))
assert.throws(() => parseWorkspaceContext({ ...contextWire, scope: { ...contextWire.scope, period_end: '2025-02-30' } }))
assert.throws(() => buildPreparationRequest(context, [], '2026-10-13', key))
assert.throws(() => buildPreparationRequest(context, ['total_assets', 'total_assets'], '2026-10-13', key))
assert.throws(() => buildPreparationRequest(context, ['injected_objective'], '2026-10-13', key))
assert.throws(() => buildPreparationRequest(context, ['total_assets'], '2025-12-30', key))
assert.equal(preparationIntent(payload), preparationIntent({ ...payload, request_id: 'different', idempotency_key: 'different' }))
assert.equal(localResearchDate(new Date('2026-10-12T17:01:00Z')), '2026-10-13')

function canonical(value: unknown): string {
    if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`
    if (value && typeof value === 'object') return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical((value as Record<string, unknown>)[key])}`).join(',')}}`
    return JSON.stringify(value)
}
const roots = payload.entity_ids.flatMap(entity => ['metric', 'excerpt'].map(kind => ({ obligation_id: `${kind}:${entity}:total_assets`, entity_id: entity })))
const manifest = {
    schema_version: 'research-preparation/v2', preparation_id: key, request: payload,
    prepared_at: new Date(Date.now() - 1000).toISOString(), expires_at: new Date(Date.now() + 3600_000).toISOString(),
    requirements: roots,
    evidence: [{ observation: { reference: { evidence_id: 'evidence-one', obligation_id: 'metric:org:SSI:total_assets', entity_id: 'org:SSI',
        coverage: 'exact', source_id: 'doc-one', source_version: 'v1', source_hash: 'a'.repeat(64), locator: 'Page 1', unit: 'VND' }, text: 'Controlled source evidence', value: '100' },
        grant: { tenant_id: 'user:7', principal_id: '7', fixture: false, revoked: false, published: true,
            access: true, process: true, persist: true, raw_display: true, derived_display: true,
            source_id: 'doc-one', source_version: 'v1', source_hash: 'a'.repeat(64) } }],
    missing_obligations: roots.filter(item => item.obligation_id !== 'metric:org:SSI:total_assets').map(item => item.obligation_id),
}
function response(value = manifest, extras: Record<string, unknown> = {}) {
    return { schema_version: 'research-preparation-response/v2', manifest: value,
        content_hash: createHash('sha256').update(canonical(value)).digest('hex'), source_state: 'partial',
        duplicate: false, model_calls: 0, rendered_text: 'Controlled source package; not a research report.', ...extras }
}
const parsed = await parsePreparation(response(), '7', payload)
assert.match(parsed.renderedText, /Controlled source evidence/)
assert.doesNotMatch((await parsePreparation(response(manifest, { rendered_text: 'UNBOUND INJECTED TEXT' }), '7', payload)).renderedText, /UNBOUND INJECTED TEXT/)
// This recorded Python fixture checks wire/hash compatibility, not runtime age.
const pythonFixture = parseResearchSourceJson(readFileSync(new URL('./fixtures/researchPreparationPython.json', import.meta.url), 'utf8')) as {
    response: { manifest: { prepared_at: string }; content_hash: string }, context: unknown, payload: typeof payload,
}
const realNow = Date.now
try {
    Date.now = () => Date.parse(pythonFixture.response.manifest.prepared_at) + 1000
    const pythonContext = parseWorkspaceContext(pythonFixture.context)
    const compatible = await parsePreparation(pythonFixture.response, pythonContext.principal_id!, pythonFixture.payload)
    assert.equal(compatible.sourceState, 'ready')
    assert.equal(compatible.coverage[0].entity, 'SSI')
    assert.equal(compatible.contentHash, pythonFixture.response.content_hash)
} finally { Date.now = realNow }
assert.equal((parseResearchSourceJson('{"epoch":647621706145729198}') as { epoch: bigint }).epoch, 647621706145729198n)
for (const malformed of ['{"x":1,"x":2}', '[1,]', '{"x":01}', '{"x":1e999}', 'true false', '"unterminated', '['.repeat(66) + ']'.repeat(66)]) {
    assert.throws(() => parseResearchSourceJson(malformed))
}
assert.deepEqual(parsed.coverage, [
    { entity: 'org:AAA', objective: 'total_assets', state: 'empty', missing: ['metric', 'excerpt'] },
    { entity: 'org:SSI', objective: 'total_assets', state: 'partial', missing: ['excerpt'] },
])
await assert.rejects(() => parsePreparation(response(), '8', payload))
await assert.rejects(() => parsePreparation(response(), '7', { ...payload, as_of: '2026-10-12' }))
await assert.rejects(() => parsePreparation(response(), '7', 'ba048192-83e7-4bb3-8704-fbfb5b83cb43'))
await assert.rejects(() => parsePreparation(response(manifest, { content_hash: 'b'.repeat(64) }), '7', payload))
await assert.rejects(() => parsePreparation(response(manifest, { source_state: 'ready' }), '7', payload))
await assert.rejects(() => parsePreparation(response(manifest, { model_calls: 1 }), '7', payload))
const wrongGrant = structuredClone(manifest); wrongGrant.evidence[0].grant.raw_display = false
await assert.rejects(() => parsePreparation(response(wrongGrant), '7', payload))
const expired = { ...manifest, expires_at: new Date(Date.now() - 100).toISOString() }
await assert.rejects(() => parsePreparation(response(expired), '7', payload))
const missingRoot = { ...manifest, requirements: roots.slice(0, 3), missing_obligations: manifest.missing_obligations.slice(0, 2) }
await assert.rejects(() => parsePreparation(response(missingRoot), '7', payload))
assert.equal(parseSourceHistory({ schema_version: 'research-preparation-history/v1', items: [{ preparation_id: key,
    question: 'Controlled metadata only', as_of: '2026-10-13', source_state: 'partial', prepared_at: manifest.prepared_at, expired: false }], next_cursor: null }).items.length, 1)
assert.throws(() => parseSourceHistory({ schema_version: 'research-preparation-history/v1', items: [], next_cursor: '../other-owner' }))

const originalAdapter = apiClient.defaults.adapter, originalAuth = useAuthStore.getState()
const originalDocument = globalThis.document, originalStorage = globalThis.localStorage
const calls: Array<{ url: string; method: string; data: unknown; csrf: unknown; authorization: unknown }> = []
try {
    Object.defineProperty(globalThis, 'document', { configurable: true, value: { cookie: 'csrftoken=csrf-for-controlled-test' } })
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: { getItem: () => null } })
    useAuthStore.setState({ accessToken: 'mock-access-token' })
    apiClient.defaults.adapter = async config => {
        assert.match(apiClient.getUri(config), /^\/api\/v2\/ai\//)
        calls.push({ url: config.url || '', method: config.method || '', data: config.data,
            csrf: config.headers.get('X-CSRFToken'), authorization: config.headers.get('Authorization') })
        return { data: JSON.stringify(config.method === 'post' ? response(manifest, { duplicate: calls.filter(item => item.method === 'post').length > 1 }) : contextWire),
            status: 200, statusText: 'OK', headers: {}, config }
    }
    const signal = new AbortController().signal
    assert.equal((await getResearchWorkspace(signal)).principal_id, '7')
    await saveSourcePreparation(context, payload, signal)
    await saveSourcePreparation(context, payload, signal)
    assert.ok(calls.every(item => !item.url.includes('research-jobs')))
    assert.equal(calls[1].data, calls[2].data)
    assert.equal(calls[1].csrf, 'csrf-for-controlled-test')
    assert.equal(calls[1].authorization, 'Bearer mock-access-token')
    const before = calls.length
    Object.defineProperty(globalThis, 'document', { configurable: true, value: { cookie: '' } })
    await assert.rejects(() => saveSourcePreparation(context, payload, signal))
    assert.equal(calls.length, before)
    let gated = true
    apiClient.defaults.adapter = async config => {
        calls.push({ url: config.url || '', method: config.method || '', data: config.data, csrf: null, authorization: null })
        if (gated && config.url?.endsWith('/research-workspace')) {
            gated = false
            throw { config, response: { status: 403, data: JSON.stringify({ error: { code: 'api_session_required' } }) } }
        }
        return { data: JSON.stringify(config.url?.endsWith('/health/') ? { status: 'ok' } : contextWire), status: 200, statusText: 'OK', headers: {}, config }
    }
    await getResearchWorkspace(signal)
    assert.ok(calls.at(-2)?.url.endsWith('/core/health/'))
    assert.ok(calls.at(-1)?.url.endsWith('/research-workspace'))
} finally {
    apiClient.defaults.adapter = originalAdapter; useAuthStore.setState(originalAuth)
    Object.defineProperty(globalThis, 'document', { configurable: true, value: originalDocument })
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: originalStorage })
}
console.log('research source contract, identity, gaps, hash, expiry, CSRF and stable retry checks passed (mock-only)')
