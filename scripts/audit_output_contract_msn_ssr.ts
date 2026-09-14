/**
 * Render two real MSN quotes saved by the Q001 audit turn.
 *
 * This is an authenticated-free SSR control: it reads the already-saved
 * snapshot, extracts the two accepted quote claims, and renders the existing
 * ChatMarkdown component.  It makes no API/model call and does not invent a
 * table header when the quote has none.
 */

import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

// The audit script lives outside frontend/node_modules, so resolve the
// installed frontend React runtime explicitly.
import { createElement } from '../frontend/node_modules/react/index.js'
import { renderToStaticMarkup } from '../frontend/node_modules/react-dom/server.js'

import { ChatMarkdown } from '../frontend/src/pages/company/ChatMarkdown'

type Control = {
    id: string
    clause_ids: string[]
    status: 'pass' | 'fail'
    observed: Record<string, unknown>
    target: Record<string, unknown>
}

function sha256(value: string): string {
    return createHash('sha256').update(value, 'utf8').digest('hex')
}

function count(text: string, pattern: RegExp): number {
    return (text.match(pattern) || []).length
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

function bodyFromSaved(path: string): Record<string, any> {
    const row = JSON.parse(readFileSync(path, 'utf8')) as Record<string, any>
    const rawBody = row.snapshot?.body
    const body = typeof rawBody === 'string' ? JSON.parse(rawBody) : rawBody
    if (!body || typeof body !== 'object') return { row }
    return { row, body }
}

function main(): void {
    const inputPath = resolve(process.argv[2] || 'output/answer_contract_audit_20260913/live/Q001.json')
    const saved = bodyFromSaved(inputPath)
    const row = saved.row || {}
    const body = saved.body || {}
    const claims = Array.isArray(body.answer?.claims) ? body.answer.claims : []
    const subsidiariesClaim = claims.find((claim: any) => claim?.concept_id === 'subsidiaries')
    const associatesClaim = claims.find((claim: any) => claim?.concept_id === 'associates')
    const subsidiariesQuote = typeof subsidiariesClaim?.quote === 'string' ? subsidiariesClaim.quote : ''
    const associatesQuote = typeof associatesClaim?.quote === 'string' ? associatesClaim.quote : ''
    const subsidiariesHtml = subsidiariesQuote
        ? renderToStaticMarkup(createElement(ChatMarkdown, { text: subsidiariesQuote }))
        : ''
    const associatesHtml = associatesQuote
        ? renderToStaticMarkup(createElement(ChatMarkdown, { text: associatesQuote }))
        : ''
    const subsidiaryTableCount = count(subsidiariesHtml, /<table\b/g)
    const subsidiaryHeaderCount = count(subsidiariesHtml, /<th\b/g)
    const associateTableCount = count(associatesHtml, /<table\b/g)
    const associateHeaderCount = count(associatesHtml, /<th\b/g)

    const controls: Control[] = [
        control(
            'MSN-SSR-001',
            ['OC06', 'OC07', 'OC08'],
            row.turn_id === '14853926-e2b0-4ea5-ba27-75de623b945c'
                && subsidiariesQuote.length > 0
                && subsidiaryTableCount === 0
                && subsidiaryHeaderCount === 0
                && subsidiariesHtml.includes('Công ty con sở hữu trực tiếp')
                && subsidiariesHtml.includes('Công ty con sở hữu gián tiếp'),
            {
                turn_id: row.turn_id || null,
                quote_present: subsidiariesQuote.length > 0,
                quote_sha256: subsidiariesQuote ? sha256(subsidiariesQuote) : null,
                quote_bytes: Buffer.byteLength(subsidiariesQuote, 'utf8'),
                table_count: subsidiaryTableCount,
                header_cell_count: subsidiaryHeaderCount,
                direct_section_present: subsidiariesHtml.includes('Công ty con sở hữu trực tiếp'),
                indirect_section_present: subsidiariesHtml.includes('Công ty con sở hữu gián tiếp'),
            },
            { saved_turn_id: '14853926-e2b0-4ea5-ba27-75de623b945c', quote_present: true, table_count: 0, header_cell_count: 0 },
        ),
        control(
            'MSN-SSR-002',
            ['OC06', 'OC07', 'OC08'],
            row.turn_id === '14853926-e2b0-4ea5-ba27-75de623b945c'
                && associatesQuote.length > 0
                && associateTableCount === 1
                && associateHeaderCount === 5
                && associatesHtml.includes('Phần lợi nhuận phát sinh trong kỳ của các công ty liên kết')
                && associatesHtml.includes('1.315.881')
                && associatesHtml.includes('25.312'),
            {
                turn_id: row.turn_id || null,
                quote_present: associatesQuote.length > 0,
                quote_sha256: associatesQuote ? sha256(associatesQuote) : null,
                quote_bytes: Buffer.byteLength(associatesQuote, 'utf8'),
                table_count: associateTableCount,
                header_cell_count: associateHeaderCount,
                profit_row_present: associatesHtml.includes('Phần lợi nhuận phát sinh trong kỳ của các công ty liên kết'),
                techcombank_value_present: associatesHtml.includes('1.315.881'),
                cholimex_value_present: associatesHtml.includes('25.312'),
            },
            { saved_turn_id: '14853926-e2b0-4ea5-ba27-75de623b945c', quote_present: true, table_count: 1, header_cell_count: 5 },
        ),
    ]
    const statusCounts = controls.reduce<Record<string, number>>((counts, item) => {
        counts[item.status] = (counts[item.status] || 0) + 1
        return counts
    }, {})
    process.stdout.write(`${JSON.stringify({
        schema: 'answer-contract-msn-ssr-controls/v1',
        runner: 'scripts/audit_output_contract_msn_ssr.ts',
        input: 'output/answer_contract_audit_20260913/live/Q001.json',
        note: 'Rendered the saved Q001 claims; no browser, API, model, or independent financial-truth judgment.',
        controls,
        status_counts: statusCounts,
    })}\n`)
}

main()
