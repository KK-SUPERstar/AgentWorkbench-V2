import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileDiff,
  Terminal,
  Wrench,
  XCircle,
} from 'lucide-react'
import { useState } from 'react'
import { useT } from '../../lib/i18n'
import { cn } from '../../lib/utils'
import { Badge } from '../../components/ui/badge'
import type { DiffRowData, TestRowData, ToolRowData } from './timeline'
import { toolStatusTone } from './timeline'

function statusKey(status: string): string {
  const normalized = status.toLowerCase()
  if (normalized === 'running' || normalized === 'pending') return 'tool.status.running'
  if (normalized === 'completed' || normalized === 'success') return 'tool.status.completed'
  if (normalized === 'failed' || normalized === 'error') return 'tool.status.failed'
  if (normalized === 'cancelled') return 'tool.status.cancelled'
  return ''
}

function ToolStatusBadge({ status }: { status: string }) {
  const t = useT()
  const key = statusKey(status)
  return (
    <Badge variant={toolStatusTone(status)}>
      {key ? t(key) : status || t('common.unknown')}
    </Badge>
  )
}

export function ToolEventCard({ tool }: { tool: ToolRowData }) {
  const t = useT()
  const [expanded, setExpanded] = useState(false)
  const failed = ['failed', 'error'].includes(tool.status.toLowerCase())
  const running = ['running', 'pending'].includes(tool.status.toLowerCase())
  const hasDetails = Boolean(tool.args || tool.result || tool.error)

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface-1/70">
      <button
        type="button"
        aria-expanded={expanded}
        disabled={!hasDetails}
        onClick={() => setExpanded((value) => !value)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-surface-2/60 disabled:cursor-default"
      >
        <span
          className={cn(
            'flex size-6 shrink-0 items-center justify-center rounded-md border',
            failed
              ? 'border-danger/30 bg-danger-dim text-danger'
              : running
                ? 'border-accent-border bg-accent-dim text-accent'
                : 'border-border bg-surface-2 text-fg-muted',
          )}
        >
          {tool.name === 'run_command' ? <Terminal size={12} /> : <Wrench size={12} />}
        </span>
        <span className="min-w-0 flex-1 truncate font-mono text-[var(--font-size-sm)] text-fg">
          {tool.name}
        </span>
        <span className="flex shrink-0 items-center gap-1.5 text-[10px] tabular-nums text-fg-subtle">
          {tool.durationMs != null ? <span>{tool.durationMs}ms</span> : null}
          {tool.exitCode != null ? (
            <span className={tool.exitCode === 0 ? 'text-fg-subtle' : 'text-danger'}>
              exit {tool.exitCode}
            </span>
          ) : null}
        </span>
        <ToolStatusBadge status={tool.status} />
        {hasDetails ? (
          expanded ? (
            <ChevronUp size={13} className="shrink-0 text-fg-subtle" />
          ) : (
            <ChevronDown size={13} className="shrink-0 text-fg-subtle" />
          )
        ) : null}
      </button>
      {expanded ? (
        <div className="flex flex-col gap-2 border-t border-border/70 px-3 py-2">
          {tool.args ? (
            <div>
              <div className="mb-1 text-[10px] uppercase tracking-[0.12em] text-fg-subtle">
                {t('chat.tool.args')}
              </div>
              <pre className="max-h-52 overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-surface-2 px-2.5 py-2 font-mono text-[11px] leading-relaxed text-fg-muted">
                {tool.args}
              </pre>
            </div>
          ) : null}
          {tool.result || tool.error ? (
            <div>
              <div className="mb-1 text-[10px] uppercase tracking-[0.12em] text-fg-subtle">
                {t('chat.tool.result')}
              </div>
              <pre
                className={cn(
                  'max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-md border px-2.5 py-2 font-mono text-[11px] leading-relaxed',
                  failed
                    ? 'border-danger/30 bg-danger-dim text-danger'
                    : 'border-border bg-surface-2 text-fg-muted',
                )}
              >
                {tool.result || tool.error}
              </pre>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

export function FileChangeCard({ diff }: { diff: DiffRowData }) {
  const t = useT()
  const [expanded, setExpanded] = useState(false)
  const lines = diff.patch.split('\n')
  const previewLimit = 24
  const truncated = lines.length > previewLimit
  const visible = expanded ? lines : lines.slice(0, previewLimit)

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface-1/70">
      <div className="flex items-center gap-2 px-3 py-2">
        <span className="flex size-6 shrink-0 items-center justify-center rounded-md border border-border bg-surface-2 text-fg-muted">
          <FileDiff size={12} />
        </span>
        <span className="min-w-0 flex-1 truncate font-mono text-[var(--font-size-sm)] text-fg" title={diff.path}>
          {diff.path || t('chat.file.pathUnknown')}
        </span>
        {diff.added != null || diff.removed != null ? (
          <span className="shrink-0 font-mono text-[10px] tabular-nums">
            <span className="text-success">+{diff.added ?? 0}</span>{' '}
            <span className="text-danger">-{diff.removed ?? 0}</span>
          </span>
        ) : null}
        {diff.status ? <Badge variant="outline">{diff.status}</Badge> : null}
      </div>
      {diff.patch ? (
        <div className="border-t border-border/70">
          <div className="max-h-80 overflow-auto bg-surface-2/70 px-2.5 py-2">
            {visible.map((line, index) => (
              <div
                key={index}
                className={cn(
                  'whitespace-pre-wrap break-words font-mono text-[11px] leading-[1.55]',
                  line.startsWith('+') && !line.startsWith('+++')
                    ? 'text-success'
                    : line.startsWith('-') && !line.startsWith('---')
                      ? 'text-danger'
                      : 'text-fg-muted',
                )}
              >
                {line || ' '}
              </div>
            ))}
          </div>
          {truncated ? (
            <button
              type="button"
              onClick={() => setExpanded((value) => !value)}
              className="flex w-full items-center justify-center gap-1 border-t border-border/70 py-1 text-[10px] text-fg-subtle hover:text-fg"
            >
              {expanded ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
              {expanded ? t('chat.collapse') : t('chat.expandPatch', { count: String(lines.length) })}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

export function TestResultCard({ test }: { test: TestRowData }) {
  const t = useT()
  const failed = test.failed != null && test.failed > 0
  const ok = !failed && (test.exitCode == null || test.exitCode === 0)
  return (
    <div
      className={cn(
        'flex items-center gap-2 rounded-lg border bg-surface-1/70 px-3 py-2',
        ok ? 'border-border' : 'border-danger/35',
      )}
    >
      {ok ? (
        <CheckCircle2 size={14} className="shrink-0 text-success" />
      ) : (
        <XCircle size={14} className="shrink-0 text-danger" />
      )}
      <div className="min-w-0 flex-1">
        <div className="truncate font-mono text-[var(--font-size-sm)] text-fg" title={test.summary}>
          {test.summary}
        </div>
        {test.passed != null || test.failed != null || test.exitCode != null ? (
          <div className="mt-0.5 flex flex-wrap gap-x-2 text-[10px] text-fg-subtle">
            {test.passed != null ? (
              <span>{t('chat.test.passed')} {test.passed}</span>
            ) : null}
            {test.failed != null ? (
              <span className={test.failed > 0 ? 'text-danger' : undefined}>
                {t('chat.test.failed')} {test.failed}
              </span>
            ) : null}
            {test.exitCode != null ? <span>exit {test.exitCode}</span> : null}
          </div>
        ) : null}
      </div>
      {test.status ? <Badge variant={ok ? 'success' : 'danger'}>{test.status}</Badge> : null}
    </div>
  )
}
