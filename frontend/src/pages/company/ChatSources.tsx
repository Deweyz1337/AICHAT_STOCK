import React from 'react'
import type {
    ChatV2Claim,
    ChatV2Evidence,
    ChatV2Presentation,
} from '../../lib/api/aiChatV2'
import { ChatMarkdown } from './ChatMarkdown'

type SourceRole = 'direct' | 'reference'

export interface ChatSourceGroup {
    /** Stable internal identity for React keys and receipt reconciliation. */
    key: string
    /** Human-readable document name; opaque hashes are deliberately omitted. */
    label: string
    /** Human-readable page/range when the receipt has page metadata. */
    location: string
    locationKind: 'page' | 'line' | null
    /** Raw scopes are retained for claim/receipt traceability. */
    scopes: string[]
    sourceRef: string
    sourceType: string
    documentKey: string
    evidenceIds: string[]
    claimIds: string[]
    sourceRoles: SourceRole[]
    excerpts: string[]
}

function asString(value: unknown): string | null {
    if (typeof value !== 'string' && typeof value !== 'number') return null
    const result = String(value).trim()
    return result || null
}

function firstString(metadata: Record<string, unknown>, keys: readonly string[]): string | null {
    for (const key of keys) {
        const value = asString(metadata[key])
        if (value) return value
    }
    return null
}

function unique(values: readonly string[]): string[] {
    return [...new Set(values.filter(Boolean))]
}

function stringList(value: unknown): string[] {
    if (!Array.isArray(value)) return []
    return unique(value.filter((item): item is string => typeof item === 'string' && item.trim().length > 0))
}

function isOpaqueIdentifier(value: string): boolean {
    const normalized = value.trim()
    if (!normalized) return true
    if (/sha256:[0-9a-f]{32,}/i.test(normalized)) return true
    if (/^(?:urn:|execution:|qualitative:|structured:|typed:|chunk:|source:)?[0-9a-f]{32,}$/i.test(normalized)) return true
    return false
}

function sourceVersion(metadata: Record<string, unknown>): string | null {
    return firstString(metadata, [
        'source_version_id',
        'document_version_id',
        'document_version',
        'version_id',
        'version',
    ])
}

function sourceDocumentId(metadata: Record<string, unknown>): string | null {
    return firstString(metadata, [
        'source_document_id',
        'document_id',
        'document_key',
        'document_uid',
        'source_uri',
        'document_uri',
        'uri',
    ])
}

function sourceCellId(metadata: Record<string, unknown>): string | null {
    return firstString(metadata, ['cell_id', 'cell_locator'])
}

function safePage(value: unknown): string | null {
    const page = asString(value)
    return page && /^\d+(?:\s*[-–]\s*\d+)?$/.test(page) ? page : null
}

function sourceLocation(metadata: Record<string, unknown>): string {
    const pageStart = safePage(metadata.page_start) || safePage(metadata.page)
    const pageEnd = safePage(metadata.page_end) || pageStart
    if (pageStart) return pageStart + (pageEnd && pageEnd !== pageStart ? `–${pageEnd}` : '')
    const line = asString(metadata.source_line)
    return line && /^(?:line|dòng)?\s*\d+(?:\s*[-–]\s*\d+)?$/i.test(line) ? line : ''
}

function sourceLocationKind(metadata: Record<string, unknown>): 'page' | 'line' | null {
    if (safePage(metadata.page_start) || safePage(metadata.page)) return 'page'
    const line = asString(metadata.source_line)
    return line && /^(?:line|dòng)?\s*\d+(?:\s*[-–]\s*\d+)?$/i.test(line) ? 'line' : null
}

function locationIdentity(metadata: Record<string, unknown>): string[] {
    const cellId = sourceCellId(metadata)
    if (cellId) return ['cell', cellId]
    const pageStart = asString(metadata.page_start) || asString(metadata.page) || ''
    const pageEnd = asString(metadata.page_end) || pageStart
    return [
        'page_start', pageStart,
        'page_end', pageEnd,
        'offset_start', asString(metadata.offset_start) || '',
        'offset_end', asString(metadata.offset_end) || '',
        'source_line', asString(metadata.source_line) || '',
        'source_locator', asString(metadata.source_locator) || '',
        'source_locator_raw', asString(metadata.source_locator_raw) || '',
    ]
}

function documentIdentity(item: ChatV2Evidence, metadata: Record<string, unknown>): string {
    const version = sourceVersion(metadata)
    const documentId = sourceDocumentId(metadata)
    if (version || documentId) {
        // Keep both pieces when available. A missing version/document ID is
        // intentionally distinct from a known one.
        return JSON.stringify(['document', version || '', documentId || ''])
    }
    const cellId = sourceCellId(metadata)
    if (cellId) {
        // Cell IDs are stable provenance identities for the structured R1/R2
        // projection. They allow the same cell to merge across route labels.
        return JSON.stringify(['cell-document', cellId])
    }
    // source_ref is the final bounded fallback. source_type stays in the
    // identity so a document chunk and structured receipt never collapse.
    return JSON.stringify(['source', item.source_type || '', item.source_ref || ''])
}

function sourceIdentity(item: ChatV2Evidence, metadata: Record<string, unknown>): string {
    const cellId = sourceCellId(metadata)
    const base = documentIdentity(item, metadata)
    // A cell is the location identity itself. This deliberately ignores
    // route-specific source_ref/source_type labels for valid same-cell R1/R2
    // receipts, while document/page/offset receipts remain type-sensitive.
    if (cellId) return JSON.stringify([base, ...locationIdentity(metadata)])
    return JSON.stringify([base, item.source_type || '', item.source_ref || '', ...locationIdentity(metadata)])
}

function friendlyLabel(item: ChatV2Evidence, metadata: Record<string, unknown>): string {
    const explicit = firstString(metadata, [
        'source_file',
        'document_name',
        'document_title',
        'source_name',
        'report_title',
        'title',
    ])
    if (explicit && !isOpaqueIdentifier(explicit)) {
        // Source metadata can contain an absolute local path or a URI. Keep
        // only a safe filename for display; the raw value stays out of HTML.
        const windowsPath = /^[a-z]:[\\/]/i.test(explicit) || explicit.startsWith('\\\\')
        if (windowsPath || !/^[a-z][a-z\d+.-]*:/i.test(explicit)) {
            const basename = explicit.split(/[\\/]/).filter(Boolean).pop()
            if (basename && basename !== '.' && basename !== '..') return basename
        }
    }
    const contextual = [
        firstString(metadata, ['ticker', 'entity']),
        firstString(metadata, ['period_end', 'period']),
    ].filter((value): value is string => Boolean(value)
        && !isOpaqueIdentifier(value as string)
        && !/^[a-z][a-z\d+.-]*:/i.test(value as string))
    if (contextual.length) return contextual.join(' · ')
    const sourceRef = asString(item.source_ref)
    if (sourceRef && !isOpaqueIdentifier(sourceRef)
        && !/^r3-relations\//i.test(sourceRef)
        && !/^(?:execution|qualitative|structured|typed|chunk|source|claim|evidence|cell|r[1-4]):/i.test(sourceRef)) {
        return sourceRef
    }
    return 'Nguồn tài liệu'
}

function rolesFromValues(values: unknown[]): SourceRole[] {
    const normalized = values.map((value) => asString(value)?.toLowerCase()).filter((value): value is string => Boolean(value))
    const roles: SourceRole[] = []
    if (normalized.some((value) => ['direct', 'claim', 'answer', 'conclusion', 'result'].includes(value))) roles.push('direct')
    if (normalized.some((value) => ['reference', 'reference_only', 'supporting', 'context', 'evidence'].includes(value))) roles.push('reference')
    return roles
}

function sourceRoles(
    item: ChatV2Evidence,
    metadata: Record<string, unknown>,
    claims: readonly ChatV2Claim[],
    presentation?: ChatV2Presentation | null,
): SourceRole[] {
    const evidence = item as ChatV2Evidence & { claim_type?: unknown; role?: unknown }
    if (presentation?.version === 'answer-content-v1') {
        // For the new policy, only accepted presentation blocks decide whether
        // a receipt supports the answer or is reference material. Evidence
        // flags such as role=data/accepted are too broad to resolve conflicts.
        return [...new Set(presentation.blocks?.flatMap((block) => {
            if (!stringList(block.evidence_ids).includes(item.evidence_id)) return []
            return rolesFromValues([
                block.role,
                block.source_role,
                block.evidence_role,
                block.kind,
                block.type,
                block.purpose,
                block.related_only === true ? 'reference' : null,
            ])
        }) || [])]
    }
    // Legacy receipts have no accepted presentation policy. Preserve the
    // explicit claim_type distinction while avoiding generic accepted/data
    // metadata that cannot establish the role of a final answer.
    const claimTypes = claims.flatMap((claim) => stringList(claim.evidence_ids).includes(item.evidence_id)
        ? [claim.claim_type]
        : [])
    return rolesFromValues([
        ...claimTypes,
        evidence.claim_type,
        metadata.claim_type,
    ])
}

function sourceExcerpt(metadata: Record<string, unknown>, claims: readonly ChatV2Claim[] = [], evidenceId = ''): string[] {
    const excerpts: string[] = []
    const appendRecordExcerpts = (record: Record<string, unknown>, includeText: boolean) => {
        const keys = includeText
            ? ['quote', 'excerpt', 'excerpt_raw', 'source_excerpt', 'citation_text', 'raw_text', 'text', 'content', 'raw_markdown']
            : ['quote', 'excerpt', 'excerpt_raw', 'source_excerpt', 'citation_text', 'raw_markdown']
        for (const key of keys) {
            const value = asString(record[key])
            if (value) excerpts.push(value)
        }
        for (const key of ['table_contract', 'typed_table_contract']) {
            const nested = record[key]
            if (!nested || typeof nested !== 'object') continue
            const value = asString((nested as Record<string, unknown>).raw_markdown)
            if (value) excerpts.push(value)
        }
    }
    appendRecordExcerpts(metadata, true)
    // Qualitative/document claims carry the original quote while receipts
    // carry only coordinates. Include it only when the claim explicitly binds
    // this receipt, so unrelated claim text cannot leak into a source row.
    if (evidenceId) {
        for (const claim of claims) {
            if (stringList(claim.evidence_ids).includes(evidenceId)) appendRecordExcerpts(claim, false)
        }
    }
    return unique(excerpts)
}

function claimIdsForEvidence(evidenceId: string, claims: readonly ChatV2Claim[], presentation?: ChatV2Presentation | null): string[] {
    const ids: string[] = []
    for (const claim of claims) {
        if (!stringList(claim.evidence_ids).includes(evidenceId)) continue
        const claimId = asString(claim.claim_id) || asString(claim.id)
        if (claimId) ids.push(claimId)
    }
    for (const block of presentation?.blocks || []) {
        if (!stringList(block.evidence_ids).includes(evidenceId)) continue
        ids.push(...stringList(block.claim_ids))
    }
    return unique(ids)
}

function scopeLabel(scope: string): string {
    const labels: Record<string, string> = {
        associates: 'Công ty liên kết',
        subsidiaries: 'Công ty con',
        contribution: 'Đóng góp',
        direct: 'Kết luận trực tiếp',
        reference: 'Tham khảo',
    }
    const normalized = asString(scope)?.toLowerCase()
    return normalized ? labels[normalized] || '' : ''
}

function roleLabel(role: SourceRole): string {
    return role === 'direct' ? 'Nguồn cho kết luận' : 'Tài liệu liên quan'
}

export function groupChatSources(
    evidence: ChatV2Evidence[],
    claims: readonly ChatV2Claim[] = [],
    presentation?: ChatV2Presentation | null,
): ChatSourceGroup[] {
    const groups = new Map<string, ChatSourceGroup>()
    for (const item of evidence) {
        const metadata = item.metadata || {}
        if (metadata.display_source === false) continue
        const key = sourceIdentity(item, metadata)
        const roles = sourceRoles(item, metadata, claims, presentation)
        const excerpts = sourceExcerpt(metadata, claims, item.evidence_id)
        const existing = groups.get(key)
        if (existing) {
            existing.scopes = unique([...existing.scopes, item.claim_scope])
            existing.evidenceIds = unique([...existing.evidenceIds, item.evidence_id])
            existing.claimIds = unique([...existing.claimIds, ...claimIdsForEvidence(item.evidence_id, claims, presentation)])
            existing.sourceRoles = unique([...existing.sourceRoles, ...roles]) as SourceRole[]
            existing.excerpts = unique([...existing.excerpts, ...excerpts])
            continue
        }
        groups.set(key, {
            key,
            label: friendlyLabel(item, metadata),
            location: sourceLocation(metadata),
            locationKind: sourceLocationKind(metadata),
            scopes: [item.claim_scope],
            sourceRef: item.source_ref,
            sourceType: item.source_type,
            documentKey: documentIdentity(item, metadata),
            evidenceIds: [item.evidence_id],
            claimIds: claimIdsForEvidence(item.evidence_id, claims, presentation),
            sourceRoles: roles,
            excerpts,
        })
    }
    return [...groups.values()]
}

export function countChatSourceDocuments(groups: readonly ChatSourceGroup[]): number {
    return new Set(groups.map((group) => group.documentKey)).size
}

export function countChatSourceLocations(groups: readonly ChatSourceGroup[]): number {
    return groups.length
}

export const ChatSources = React.memo(function ChatSources({
    evidence,
    claims = [],
    presentation,
    title,
    pageLabel,
    documentLabel = 'tài liệu',
    locationLabel = 'vị trí trích dẫn',
    excerptLabel = 'Xem trích đoạn bằng chứng',
}: {
    evidence: ChatV2Evidence[]
    claims?: readonly ChatV2Claim[]
    presentation?: ChatV2Presentation | null
    title: string
    pageLabel: string
    documentLabel?: string
    locationLabel?: string
    excerptLabel?: string
}) {
    const groups = groupChatSources(evidence, claims, presentation)
    if (!groups.length) return null
    const documentCount = countChatSourceDocuments(groups)
    const locationCount = countChatSourceLocations(groups)
    return <details className="mt-3 border-t border-[#2a2a2a] pt-2 text-xs text-muted-foreground">
        <summary className="cursor-pointer font-semibold text-[#d5c4ab]">
            {title} ({documentCount} {documentLabel}, {locationCount} {locationLabel})
        </summary>
        <ul className="mt-2 space-y-2">{groups.map((source) => {
            const friendlyScopes = source.scopes.map(scopeLabel).filter(Boolean)
            const roles = source.sourceRoles.map(roleLabel)
            return <li key={source.key}>
                <div className="font-semibold">{source.label}{source.location
                    ? ` · ${source.locationKind === 'line' ? 'dòng' : pageLabel} ${source.location}`
                    : ''}</div>
                {friendlyScopes.length ? <div aria-label={friendlyScopes.join('; ')} className="break-words">
                    {friendlyScopes.join('; ')}
                </div> : null}
                {roles.length ? <div className="text-[11px] opacity-80">{unique(roles).join('; ')}</div> : null}
                {source.excerpts.map((excerpt, index) => <details key={`${source.key}-excerpt-${index}`} className="mt-1 rounded border border-[#303030] px-2 py-1">
                    <summary className="cursor-pointer">{excerptLabel}</summary>
                    <div className="mt-1 max-h-80 overflow-auto text-[11px] text-[#cfcfcf]"><ChatMarkdown text={excerpt} policy="answer-content-v1" /></div>
                </details>)}
            </li>
        })}</ul>
    </details>
})
