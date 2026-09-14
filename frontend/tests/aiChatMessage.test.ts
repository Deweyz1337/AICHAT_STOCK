import assert from 'node:assert/strict'

import {
    applyChatEvent,
    messageFromTurn,
    messagesFromTurns,
} from '../src/lib/hooks/useAiChatV2'
import type { ChatV2Evidence, ChatV2Presentation, ChatV2RoutingMetadata, ChatV2Turn } from '../src/lib/api/aiChatV2'
import { chatNoticeKind, formatChatMarkdown } from '../src/lib/aiChatPresentation'

const evidence: ChatV2Evidence = {
    evidence_id: 'e1',
    source_type: 'structured_financial',
    source_ref: 'fixture://e1',
    claim_scope: 'net_revenue',
    metadata: { ticker: 'DGW', page: 10 },
}

const claim = {
    claim_id: 'c1',
    metric: 'net_revenue',
    value: '100',
    unit: 'VND',
    period: '2025-12-31',
    evidence_ids: ['e1'],
}

const presentation: ChatV2Presentation = {
    version: 'answer-content-v1',
    blocks: [{ kind: 'result', claim_ids: ['claim:c1'], evidence_ids: ['e1'] }],
}

const routing: ChatV2RoutingMetadata = {
    selected_routes: ['R1'],
    presentation,
}

function turn(overrides: Partial<ChatV2Turn> = {}): ChatV2Turn {
    return {
        turn_id: 'turn-1',
        conversation_id: 'conversation-1',
        input_text: 'Doanh thu?',
        status: 'completed',
        sequence: 3,
        capability_id: 'financial_fact',
        answer: {
            state: 'full',
            capability_id: 'financial_fact',
            text: 'Doanh thu là 100 VND.',
            claims: [claim],
            degradation: null,
            routing,
        },
        error: null,
        evidence: [evidence],
        events_url: '/events',
        ...overrides,
    }
}

const finalMessage = messageFromTurn(turn())
assert.equal(finalMessage.state, 'full')
assert.deepEqual(finalMessage.claims, [claim])
assert.strictEqual(finalMessage.presentation, presentation)
assert.strictEqual(finalMessage.routing, routing)
assert.deepEqual(finalMessage.evidence, [evidence])
assert.deepEqual(finalMessage.routes, ['R1'])
assert.equal(formatChatMarkdown('Đã soạn sẵn.', presentation), 'Đã soạn sẵn.')
assert.equal(chatNoticeKind('Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.', 'partial', 0, presentation), null)

const streamed = applyChatEvent(
    { ...finalMessage, text: '' },
    {
        sequence: 1,
        event: 'meta',
        data: {
            state: 'partial',
            claims: [claim],
            routing_metadata: routing,
            evidence: [evidence],
        },
    },
)
assert.equal(streamed.state, 'partial')
assert.deepEqual(streamed.claims, [claim])
assert.strictEqual(streamed.presentation, presentation)
assert.strictEqual(streamed.routing, routing)
assert.deepEqual(streamed.evidence, [evidence])

const withToken = applyChatEvent(streamed, {
    sequence: 2,
    event: 'token',
    data: { text: 'Nội dung đã chốt.' },
})
assert.equal(withToken.text, 'Nội dung đã chốt.')
assert.equal(withToken.state, 'partial')
assert.strictEqual(withToken.presentation, presentation)

const afterDone = applyChatEvent(withToken, {
    sequence: 3,
    event: 'done',
    data: { answer: { state: 'full', claims: [claim], routing } },
})
assert.equal(afterDone.state, 'full')
assert.deepEqual(afterDone.claims, [claim])
assert.strictEqual(afterDone.presentation, presentation)
assert.equal(afterDone.text, 'Nội dung đã chốt.')

const legacy = turn({
    turn_id: 'turn-legacy',
    answer: {
        state: 'partial',
        capability_id: 'financial_fact',
        text: 'Kết quả cũ',
        claims: [claim],
        degradation: 'partial',
        routing: { selected_routes: ['R1'] },
    },
})
const history = messagesFromTurns([turn(), legacy])
assert.deepEqual(history.map((item) => item.role), ['user', 'assistant', 'user', 'assistant'])
assert.strictEqual(history[1].presentation, presentation)
assert.equal(history[3].presentation, null)
assert.equal(history[3].state, 'partial')
assert.deepEqual(history[3].claims, [claim])
assert.deepEqual(history[3].routing, { selected_routes: ['R1'] })
assert.equal(chatNoticeKind(history[3].text, history[3].degradation, history[3].evidence.length), 'partial')

console.log('aiChatV2 message snapshots preserve policy metadata across history and events')
