import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { ChatMarkdown } from '../src/pages/company/ChatMarkdown'
import { chatNoticeKind, formatChatMarkdown } from '../src/lib/aiChatPresentation'

const prefix = 'Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.'
const table = '| Chỉ tiêu | Công ty A | Công ty B |\n|---|---:|---:|\n| Lợi nhuận | 1.315.881 | - |\n| **Số dư** | **36.705.567** | (13.296) |'
const original = `${prefix}\n${prefix}\nKỳ báo cáo 2026-03-31: # Thuyết minh\n\n${table}`
const html = renderToStaticMarkup(createElement(ChatMarkdown, { text: original }))
assert.equal(html.split(prefix).length - 1, 1)
assert.match(html, /<table/)
assert.equal((html.match(/<tr>/g) || []).length, 3)
assert.match(html, /<strong>36\.705\.567<\/strong>/)
assert.match(html, /1\.315\.881/)
assert.match(html, /\(13\.296\)/)
assert.match(html, /overflow-x-auto/)
assert.equal(formatChatMarkdown(formatChatMarkdown(original)), formatChatMarkdown(original))
assert.equal(chatNoticeKind(prefix, 'partial_structured_block', 1), null)
assert.equal(chatNoticeKind('Chưa tìm được số', 'obligations_incomplete', 0), 'insufficient')
assert.equal(chatNoticeKind('Đã tìm được một phần', 'partial_structured_block', 1), 'partial')
const unsafe = renderToStaticMarkup(createElement(ChatMarkdown, { text: '<script>alert(1)</script>\n\n[x](javascript:alert)\n\n![x](https://example.com/tracker)' }))
assert.doesNotMatch(unsafe, /<script|javascript:|<img/)
console.log('Chat Markdown table, notices and safe rendering tests passed')
