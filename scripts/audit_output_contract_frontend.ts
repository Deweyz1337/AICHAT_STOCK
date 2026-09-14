/**
 * Deterministic SSR controls for the answer-output contract audit.
 *
 * This file deliberately renders the existing React components and calls the
 * existing source-grouping helper.  It does not start Vite, open a browser,
 * make an API request, or replace the application's presenter.
 *
 * The final snapshot/reconnect path still needs an authenticated browser
 * integration run; the Python runner records that as a separate live check.
 */

// Resolve the frontend's installed React runtime explicitly because this
// audit script lives outside frontend/node_modules.
import { createElement } from '../frontend/node_modules/react/index.js'
import { renderToStaticMarkup } from '../frontend/node_modules/react-dom/server.js'

import { formatChatMarkdown } from '../frontend/src/lib/aiChatPresentation'
import { ChatMarkdown } from '../frontend/src/pages/company/ChatMarkdown'
import { groupChatSources } from '../frontend/src/pages/company/ChatSources'

type Control = {
    id: string
    clause_ids: string[]
    status: 'pass' | 'fail'
    observed: Record<string, unknown>
    target: Record<string, unknown>
}

function control(
    id: string,
    clause_ids: string[],
    ok: boolean,
    observed: Record<string, unknown>,
    target: Record<string, unknown>,
): Control {
    return { id, clause_ids, status: ok ? 'pass' : 'fail', observed, target }
}

function countText(text: string, needle: string): number {
    return text.split(needle).length - 1
}

function markdownControls(): Control[] {
    const prefix = 'Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.'
    const table = '| Chỉ tiêu | Công ty A | Công ty B |\n|---|---:|---:|\n| Lợi nhuận | 1.315.881 | — |\n| **Số dư** | **36.705.567** | (13.296)'
    const original = `${prefix}\n${prefix}\nKỳ báo cáo 2026-03-31: # Thuyết minh\n\n${table}`
    const html = renderToStaticMarkup(createElement(ChatMarkdown, { text: original }))
    const normalized = formatChatMarkdown(original)
    const unsafe = renderToStaticMarkup(createElement(ChatMarkdown, {
        text: '<script>alert(1)</script>\n\n[x](javascript:alert)\n\n![x](https://example.com/tracker)',
    }))

    return [
        control(
            'SSR-001',
            ['OC07', 'OC08'],
            countText(html, prefix) === 1,
            { prefix_occurrences: countText(html, prefix) },
            { prefix_occurrences: 1 },
        ),
        control(
            'SSR-002',
            ['OC07', 'OC08'],
            html.includes('<table') && countText(html, '<tr>') === 3,
            { table: html.includes('<table'), row_count: countText(html, '<tr>') },
            { table: true, row_count: 3 },
        ),
        control(
            'SSR-003',
            ['OC04', 'OC07', 'OC08'],
            html.includes('1.315.881') && html.includes('(13.296)') && html.includes('—') && html.includes('<strong>36.705.567</strong>'),
            {
                positive_value: html.includes('1.315.881'),
                parenthesized_negative: html.includes('(13.296)'),
                dash_cell: html.includes('—'),
                emphasized_value: html.includes('<strong>36.705.567</strong>'),
            },
            { positive_value: true, parenthesized_negative: true, dash_cell: true, emphasized_value: true },
        ),
        control(
            'SSR-004',
            ['OC07'],
            formatChatMarkdown(formatChatMarkdown(original)) === normalized,
            { idempotent: formatChatMarkdown(formatChatMarkdown(original)) === normalized },
            { idempotent: true },
        ),
        control(
            'SSR-005',
            ['OC07', 'OC08'],
            !/<script|javascript:|<img/.test(unsafe),
            { unsafe_markup_emitted: /<script|javascript:|<img/.test(unsafe) },
            { unsafe_markup_emitted: false },
        ),
    ]
}

function sourceControls(): Control[] {
    const base = {
        evidence_id: 'a',
        source_type: 'document_chunk',
        source_ref: 'chunk-one',
        claim_scope: 'associates',
        metadata: { document_version_id: 'v1', source_file: 'MSN_Q1_2026.pdf', page_start: 53, page_end: 53 },
    }
    const samePosition = groupChatSources([
        base,
        { ...base, evidence_id: 'b', claim_scope: 'contribution' },
    ]).length
    const differentPage = groupChatSources([
        base,
        { ...base, evidence_id: 'c', metadata: { ...base.metadata, page_start: 54 } },
    ]).length
    const differentSourceType = groupChatSources([
        { ...base, evidence_id: 'e', metadata: { source_file: 'MSN.pdf', document_id: 'doc-msn', page_start: 53, page_end: 53 } },
        { ...base, evidence_id: 'f', source_type: 'structured_cell', claim_scope: 'net_revenue', metadata: { source_file: 'SSI.pdf', document_id: 'doc-ssi', page_start: 53, page_end: 53 } },
    ]).length
    const differentDocumentFallback = groupChatSources([
        { ...base, evidence_id: 'g', metadata: { source_file: 'MSN.pdf', document_id: 'doc-msn', page_start: 53, page_end: 53 } },
        { ...base, evidence_id: 'h', metadata: { source_file: 'SSI.pdf', document_id: 'doc-ssi', page_start: 53, page_end: 53 } },
    ]).length

    return [
        control(
            'SRC-001',
            ['OC09'],
            samePosition === 1,
            { groups: samePosition },
            { groups: 1 },
        ),
        control(
            'SRC-002',
            ['OC09'],
            differentPage === 2,
            { groups: differentPage },
            { groups: 2 },
        ),
        control(
            'SRC-003',
            ['OC09'],
            differentSourceType === 2,
            { groups: differentSourceType },
            { groups: 2 },
        ),
        control(
            'SRC-004',
            ['OC09'],
            differentDocumentFallback === 2,
            { groups: differentDocumentFallback },
            { groups: 2 },
        ),
    ]
}

const controls = [...markdownControls(), ...sourceControls()]
const output = {
    schema: 'answer-contract-frontend-controls/v1',
    runner: 'scripts/audit_output_contract_frontend.ts',
    note: 'SSR controls exercise existing React components; authenticated hook/final-snapshot integration remains a live/runtime check.',
    controls,
    status_counts: controls.reduce<Record<string, number>>((counts, item) => {
        counts[item.status] = (counts[item.status] || 0) + 1
        return counts
    }, {}),
}
process.stdout.write(`${JSON.stringify(output)}\n`)
