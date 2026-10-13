import assert from 'node:assert/strict'

import {
    applyChatEvent,
    messageFromTurn,
    messagesFromTurns,
    type ChatV2Message,
} from '../src/lib/hooks/useAiChatV2'
import type { ChatV2Turn } from '../src/lib/api/aiChatV2'
import { routeForCapability, routesForRoutingMetadata } from '../src/lib/aiChatRouting'

function completedTurn(overrides: Partial<ChatV2Turn> = {}): ChatV2Turn {
    return {
        turn_id: 'turn-r4-1',
        conversation_id: 'conversation-r4-1',
        input_text: 'Phân tích SSI',
        status: 'completed',
        sequence: 4,
        capability_id: 'complex_question_answer',
        answer: {
            state: 'full',
            capability_id: 'complex_question_answer',
            text: 'Nội dung chính thức từ snapshot cuối.',
            claims: [{ claim_id: 'claim-1', evidence_ids: ['evidence-1'] }],
            routing: {
                selected_routes: ['R4'],
                presentation: { version: 'answer-content-v1', blocks: [] },
            },
        },
        error: null,
        evidence: [{
            evidence_id: 'evidence-1',
            source_type: 'R1',
            source_ref: 'SSI:2024',
            claim_scope: 'metric:operating_revenue:SSI:2024',
            metadata: { source_file: 'Bao cao SSI 2024.pdf', page: '8' },
        }],
        events_url: '/api/v2/ai/chat/turns/turn-r4-1/events',
        complex_revalidate_at: new Date(Date.now() + 60_000).toISOString(),
        ...overrides,
    }
}

const now = Date.now()
const turn = completedTurn()
const message = messageFromTurn(turn)
assert.equal(routeForCapability('complex_question_answer'), 'R4')
assert.deepEqual(routesForRoutingMetadata(turn.answer?.routing), ['R4'])
assert.equal(message.routeId, 'R4')
assert.equal(message.text, 'Nội dung chính thức từ snapshot cuối.')
assert.deepEqual(message.evidence.map((item) => item.evidence_id), ['evidence-1'])
assert.ok(message.complexRevalidateAt)
assert.ok(message.complexRevalidateAt >= now)
assert.ok(message.complexRevalidateAt <= now + 20_100, 'browser revalidation deadline stays locally bounded')

const initial: ChatV2Message = {
    ...message,
    text: '',
    status: 'streaming',
    evidence: [],
    claims: [],
    complexPhase: undefined,
}
const progress = applyChatEvent(initial, {
    sequence: 1,
    event: 'meta',
    data: { capability_id: 'complex_question_answer', phase: 'checking_sources' },
})
assert.equal(progress.complexPhase, 'checking_sources')
const streamed = applyChatEvent(progress, {
    sequence: 2,
    event: 'token',
    data: { token: 'temporary streamed text' },
})
assert.equal(streamed.text, 'temporary streamed text')

const authoritative = messageFromTurn(turn)
assert.equal(authoritative.text, 'Nội dung chính thức từ snapshot cuối.')
assert.notEqual(authoritative.text, streamed.text)
assert.deepEqual(authoritative.evidence.map((item) => item.evidence_id), ['evidence-1'])
const reloadedHistory = messagesFromTurns([turn])
assert.equal(reloadedHistory.length, 2)
assert.equal(reloadedHistory[0].role, 'user')
assert.equal(reloadedHistory[1].routeId, 'R4')
assert.equal(reloadedHistory[1].text, 'Nội dung chính thức từ snapshot cuối.')

console.log('complex Chat message, route, progress, authority, and history mapping tests passed')
