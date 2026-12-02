import { Check, Copy } from 'lucide-react'
import { memo, useRef, useState, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import rehypeHighlight from 'rehype-highlight'
import remarkGfm from 'remark-gfm'
import { useT } from '../../lib/i18n'
import { cn, copyText } from '../../lib/utils'

function CodeBlock({ children }: { children?: ReactNode }) {
  const t = useT()
  const preRef = useRef<HTMLPreElement>(null)
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    const text = preRef.current?.innerText ?? ''
    if (!text) return
    await copyText(text)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1_400)
  }

  return (
    <div className="code-block group relative">
      <button
        type="button"
        onClick={() => void copy()}
        aria-label={t('chat.copy')}
        className="absolute right-2 top-2 z-10 flex size-6 items-center justify-center rounded-md border border-white/10 bg-black/35 text-fg-muted opacity-0 transition-opacity hover:text-fg focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)] group-hover:opacity-100"
      >
        {copied ? <Check size={12} /> : <Copy size={12} />}
      </button>
      <pre ref={preRef}>{children}</pre>
    </div>
  )
}

export const MarkdownMessage = memo(function MarkdownMessage({
  text,
  className,
}: {
  text: string
  className?: string
}) {
  return (
    <div className={cn('md-body text-fg', className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        components={{
          pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
          a: ({ children, ...props }) => (
            <a {...props} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
})
