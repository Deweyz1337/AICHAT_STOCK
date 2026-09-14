import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import {
    ChatSources,
    countChatSourceDocuments,
    countChatSourceLocations,
    groupChatSources,
} from '../src/pages/company/ChatSources'
import type { ChatV2Claim, ChatV2Evidence, ChatV2Presentation } from '../src/lib/api/aiChatV2'
const source = {evidence_id: 'a', source_type: 'document_chunk', source_ref: 'chunk-one', claim_scope: 'associates',
    metadata: {document_version_id: 'v1', source_file: 'MSN_Q1_2026.pdf', page_start: 53, page_end: 53}}
const shared = [source, {...source, evidence_id: 'b', claim_scope: 'contribution'}]
assert.equal(groupChatSources(shared).length, 1)
assert.equal(groupChatSources([...shared, {...source, metadata: {...source.metadata, page_start: 54}}]).length, 2)
const html = renderToStaticMarkup(createElement(ChatSources, {evidence: shared, title: 'Nguồn', pageLabel: 'trang'}))
assert.match(html, /Nguồn \(1 tài liệu, 1 vị trí trích dẫn\)/)
assert.match(html, /MSN_Q1_2026.pdf/)
assert.match(html, /trang 53/)
assert.match(html, /Công ty liên kết; Đóng góp/)
assert.doesNotMatch(html, /href=/)

const twoDocumentsWithoutVersion: ChatV2Evidence[] = [
    {
        evidence_id: 'doc-a', source_type: 'document_chunk', source_ref: 'same-locator', claim_scope: 'associates',
        metadata: { document_id: 'document-a', page: 7, source_file: 'D:\\private\\MSN-a.pdf' },
    },
    {
        evidence_id: 'doc-b', source_type: 'document_chunk', source_ref: 'same-locator', claim_scope: 'associates',
        metadata: { document_id: 'document-b', page: 7, source_file: 'D:\\private\\MSN-b.pdf' },
    },
]
const documentGroups = groupChatSources(twoDocumentsWithoutVersion)
assert.equal(documentGroups.length, 2)
assert.equal(countChatSourceDocuments(documentGroups), 2)
assert.equal(countChatSourceLocations(documentGroups), 2)
const pathHtml = renderToStaticMarkup(createElement(ChatSources, {
    evidence: [twoDocumentsWithoutVersion[0]],
    title: 'Nguồn',
    pageLabel: 'trang',
}))
assert.match(pathHtml, /MSN-a\.pdf/)
assert.doesNotMatch(pathHtml, /private/)

const sameDocumentDifferentPages = groupChatSources([
    { ...source, evidence_id: 'page-14', metadata: { ...source.metadata, page_start: 14 } },
    { ...source, evidence_id: 'page-53' },
])
assert.equal(sameDocumentDifferentPages.length, 2)
assert.equal(countChatSourceDocuments(sameDocumentDifferentPages), 1)
assert.equal(countChatSourceLocations(sameDocumentDifferentPages), 2)

const sameCellReceipts: ChatV2Evidence[] = [
    {
        evidence_id: 'r1', source_type: 'structured_financial', source_ref: 'R1:cell-1', claim_scope: 'associates',
        metadata: {
            cell_id: 'cell-1', document_id: 'doc-1', document_version_id: 'version-1', role: 'data', accepted: true,
            source_file: 'D:\\private\\MSN.pdf', page: 14,
        },
    },
    {
        evidence_id: 'r2', source_type: 'structured_cell', source_ref: 'R2:cell-1', claim_scope: 'contribution',
        metadata: {
            cell_id: 'cell-1', document_id: 'doc-1', document_version_id: 'version-1', role: 'data', accepted: true,
            source_file: 'D:\\private\\MSN.pdf', page: 14,
        },
    },
]
const sameCellClaims: ChatV2Claim[] = [
    { claim_id: 'claim-direct', evidence_ids: ['r1'], quote: '| Chỉ tiêu | Giá trị |\n| --- | --- |\n| Doanh thu | 100 |' },
    { claim_id: 'claim-reference', evidence_ids: ['r2'] },
]
const acceptedPresentation: ChatV2Presentation = {
    version: 'answer-content-v1',
    blocks: [
        { kind: 'result', claim_ids: ['claim-direct'], evidence_ids: ['r1'] },
        { kind: 'reference', claim_ids: ['claim-reference'], evidence_ids: ['r2'], related_only: true },
    ],
}
const sameCellGroups = groupChatSources(sameCellReceipts, sameCellClaims, acceptedPresentation)
assert.equal(sameCellGroups.length, 1)
assert.deepEqual(sameCellGroups[0].evidenceIds, ['r1', 'r2'])
assert.deepEqual(sameCellGroups[0].claimIds, ['claim-direct', 'claim-reference'])
assert.deepEqual(sameCellGroups[0].sourceRoles, ['direct', 'reference'])
assert.equal(countChatSourceDocuments(sameCellGroups), 1)
const sameCellHtml = renderToStaticMarkup(createElement(ChatSources, {
    evidence: sameCellReceipts,
    claims: sameCellClaims,
    presentation: acceptedPresentation,
    title: 'Nguồn',
    pageLabel: 'trang',
}))
assert.match(sameCellHtml, /Nguồn cho kết luận/)
assert.match(sameCellHtml, /Tài liệu liên quan/)
assert.match(sameCellHtml, /<table\b/)
assert.doesNotMatch(sameCellHtml, /href=/)

const policyReferenceOnly = groupChatSources([
    {
        evidence_id: 'reference-only', source_type: 'document_chunk', source_ref: 'chunk-reference', claim_scope: 'associates',
        metadata: { document_version_id: 'version-ref', document_id: 'doc-ref', claim_type: 'direct', role: 'direct', accepted: true },
    },
], [], {
    version: 'answer-content-v1',
    blocks: [{ kind: 'reference', claim_ids: [], evidence_ids: ['reference-only'], related_only: true }],
})
assert.deepEqual(policyReferenceOnly[0].sourceRoles, ['reference'])

const opaqueSource: ChatV2Evidence = {
    evidence_id: 'opaque',
    source_type: 'structured_financial',
    source_ref: 'urn:sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
    claim_scope: 'requirements_unresolved',
    metadata: {
        source_locator: 'sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb:page:1',
        document_version_id: 'sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
    },
}
const opaqueHtml = renderToStaticMarkup(createElement(ChatSources, { evidence: [opaqueSource], title: 'Nguồn', pageLabel: 'trang' }))
assert.doesNotMatch(opaqueHtml, /sha256/i)
assert.doesNotMatch(opaqueHtml, /requirements_unresolved/)
assert.doesNotMatch(opaqueHtml, /href=/)
console.log('Source grouping preserves distinct positions and describes shared provenance')
