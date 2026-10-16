import assert from 'node:assert/strict'

import { routesForRoutingMetadata } from '../src/lib/aiChatRouting'
import type { ChatV2Evidence } from '../src/lib/api/aiChatV2'
import { countChatSourceDocuments, groupChatSources } from '../src/pages/company/ChatSources'

const executed = {
    step_id: 'step-1', obligation_id: 'goal-1', route_id: 'R2',
    status: 'partial', claim_count: 1, evidence_ids: ['source-1'],
}
const fallback = (results: unknown[]) => routesForRoutingMetadata({
    execution_contract: 'request-execution/v3', obligation_results: results,
})

assert.deepEqual(fallback([executed, { ...executed, route_id: 'R3' }, executed]), ['R2', 'R3'])
assert.deepEqual(routesForRoutingMetadata({
    selected_routes: ['R1', 'R1'], execution_contract: 'request-execution/v3',
    obligation_results: [executed],
}), ['R1'], 'explicit selected routes retain their established precedence')
assert.deepEqual(routesForRoutingMetadata({
    execution_contract: 'request-execution/v2', obligation_results: [executed],
}), [], 'a legacy contract cannot manufacture executed routes')
for (const mutation of [
    { step_id: '' }, { obligation_id: ' ' }, { route_id: 'R5' },
    { status: 'failed' }, { claim_count: 0 }, { claim_count: 1.5 },
    { evidence_ids: [] }, { evidence_ids: [''] }, { evidence_ids: [7] },
]) {
    assert.deepEqual(fallback([executed, { ...executed, ...mutation }]), [],
        `mixed valid/invalid execution results must fail closed: ${JSON.stringify(mutation)}`)
}
assert.deepEqual(fallback([executed, null]), [])
assert.deepEqual(fallback([]), [])

const receipt = (id: string, metadata: Record<string, unknown> = {}): ChatV2Evidence => ({
    evidence_id: id, source_type: 'document_chunk',
    source_ref: 'r3-relations/fixture/source/opaque', claim_scope: 'source-fact',
    metadata: {
        source_document_id: 'document-A', source_version_id: 'version-A',
        source_locator_raw: 'page:3:line:1', excerpt_raw: 'Nguyên văn nguồn A.',
        ...metadata,
    },
})
const merged = groupChatSources([receipt('a'), receipt('b')])
assert.equal(merged.length, 1)
assert.deepEqual(merged[0].evidenceIds, ['a', 'b'])
assert.deepEqual(merged[0].excerpts, ['Nguyên văn nguồn A.'])
assert.notEqual(merged[0].label, 'r3-relations/fixture/source/opaque',
    'an internal relation identifier is not a friendly source label')

const separated = groupChatSources([
    receipt('a'),
    receipt('different-document', { source_document_id: 'document-B' }),
    receipt('different-version', { source_version_id: 'version-B' }),
    receipt('different-location', { source_locator_raw: 'page:3:line:2' }),
])
assert.equal(separated.length, 4, 'document, version and raw locator must each preserve source identity')
assert.equal(countChatSourceDocuments(separated), 3)
assert.equal(groupChatSources([receipt('hidden', { display_source: false })]).length, 0)

console.log('Chat integration routing and source identity compatibility tests passed')
