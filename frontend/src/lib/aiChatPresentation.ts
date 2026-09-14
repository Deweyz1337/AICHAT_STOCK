import type { ChatV2Presentation } from './api/aiChatV2'

const partialIntroductions = [
    'Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.',
    'Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.',
]

export type ChatPresentationPolicy = ChatV2Presentation | string | null | undefined

export function isAnswerContentPolicy(policy: ChatPresentationPolicy): boolean {
    return (typeof policy === 'string' ? policy : policy?.version) === 'answer-content-v1'
}

/** Older saved answers can contain repeated validation notices. Keep one. */
export function formatChatMarkdown(text: string, policy?: ChatPresentationPolicy): string {
    // The server's answer-content-v1 text is already final.  In particular,
    // do not trim or de-duplicate it because the API payload is the durable
    // source shared by snapshot, SSE reconciliation, and history.
    if (isAnswerContentPolicy(policy)) return text
    let body = text.trimStart()
    let introduction = ''
    while (true) {
        const prefix = partialIntroductions.find(value => body.startsWith(value))
        if (!prefix) break
        introduction ||= prefix
        body = body.slice(prefix.length).trimStart()
    }
    // Older extractive answers placed a Markdown heading on the period line.
    body = body.replace(/^(Kỳ báo cáo \d{4}-\d{2}-\d{2}:) (?=#{1,6} )/, '$1\n\n')
    return introduction ? `${introduction}\n\n${body}` : body
}

export function chatNoticeKind(
    text: string,
    degradation: string | null,
    evidenceCount: number,
    policy?: ChatPresentationPolicy,
): 'partial' | 'insufficient' | 'degradation' | null {
    // New-policy answers contain their own final limitation text.  The UI
    // must not infer a second notice from degradation, text, or source count.
    if (isAnswerContentPolicy(policy)) return null
    if (!degradation || ['macro_out_of_scope', 'capability_clarification', 'requirements_unresolved'].includes(degradation)) return null
    if (partialIntroductions.some(prefix => text.trimStart().startsWith(prefix))) return null
    if (['partial', 'partial_structured_block', 'obligations_incomplete', 'semantic_validation_partial'].includes(degradation)) {
        return evidenceCount > 0 ? 'partial' : 'insufficient'
    }
    return 'degradation'
}
