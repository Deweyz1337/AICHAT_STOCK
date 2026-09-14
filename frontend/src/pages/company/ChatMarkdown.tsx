import React from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { formatChatMarkdown, type ChatPresentationPolicy } from '../../lib/aiChatPresentation'

export const ChatMarkdown = React.memo(function ChatMarkdown({ text, policy }: { text: string; policy?: ChatPresentationPolicy }) {
    return (
        <div className="min-w-0 max-w-full break-words leading-relaxed [&_p]:my-2 [&_p]:whitespace-pre-wrap [&_h1]:my-3 [&_h1]:font-semibold [&_h2]:my-3 [&_h2]:font-semibold [&_h3]:my-2 [&_h3]:font-semibold [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_pre]:overflow-x-auto [&_pre]:p-3 [&_blockquote]:border-l-2 [&_blockquote]:border-amber-400 [&_blockquote]:pl-3">
            <Markdown
                remarkPlugins={[remarkGfm]}
                skipHtml
                disallowedElements={['img']}
                components={{
                    table: ({ children }) => (
                        <div className="my-3 max-w-full overflow-x-auto rounded border border-[#3a3a3a]" role="region" aria-label="Bảng dữ liệu" tabIndex={0}>
                            <table className="w-full border-collapse text-xs tabular-nums">{children}</table>
                        </div>
                    ),
                    th: ({ children, style }) => <th scope="col" style={style} className="min-w-28 border-b border-r border-[#3a3a3a] bg-[#252525] px-3 py-2 text-right font-semibold first:min-w-56 first:text-left">{children}</th>,
                    td: ({ children, style }) => <td style={style} className="border-b border-r border-[#303030] px-3 py-2 text-right align-top first:text-left">{children}</td>,
                    a: ({ children, href }) => <a href={href} target="_blank" rel="noopener noreferrer" className="text-sky-300 underline">{children}</a>,
                }}
            >{formatChatMarkdown(text, policy)}</Markdown>
        </div>
    )
})
