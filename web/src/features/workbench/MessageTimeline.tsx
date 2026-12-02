import { ArrowDown, Bot, Info, Loader2, MessageSquare, User } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import type { Json, LiveTurn, UnifiedMessage } from '../../api/types'
import type { MessageStatusEntry } from '../../stores/events'
import { useT } from '../../lib/i18n'
import { cn, formatTime } from '../../lib/utils'
import { Badge } from '../../components/ui/badge'
import { EmptyState } from '../../components/ui/empty-state'
import { LoadingBlock } from '../../components/ui/spinner'
import { MarkdownMessage } from './MarkdownMessage'
import { FileChangeCard, TestResultCard, ToolEventCard } from './TimelineCards'
import {
  buildTimeline,
  messageStatusKey,
  messageStatusTone,
  type MessageRowData,
  type TimelineRow,
} from './timeline'

interface TimelineProps {
  messages: UnifiedMessage[]
  events: Json[]
  live?: LiveTurn
  statusOverrides: Record<string, MessageStatusEntry>
  isLoading: boolean
  hasOlder: boolean
  isFetchingOlder: boolean
  onLoadOlder: () => void
  onOpenMessage: (message: UnifiedMessage) => void
}

export function MessageTimeline({
  messages,
  events,
  live,
  statusOverrides,
  isLoading,
  hasOlder,
  isFetchingOlder,
  onLoadOlder,
  onOpenMessage,
}: TimelineProps) {
  const t = useT()
  const scrollRef = useRef<HTMLDivElement>(null)
  const atBottomRef = useRef(true)
  const [atBottom, setAtBottom] = useState(true)
  const [hasNew, setHasNew] = useState(false)
  const requestedOlderRef = useRef(false)
  const anchorRef = useRef<{ height: number; scrollTop: number } | null>(null)
  const prevCountRef = useRef(0)
  const prevFirstKeyRef = useRef<string | null>(null)
  const smoothUntilRef = useRef(0)
  const hasOlderRef = useRef(hasOlder)
  const fetchingOlderRef = useRef(isFetchingOlder)
  hasOlderRef.current = hasOlder
  fetchingOlderRef.current = isFetchingOlder

  const rows = useMemo(
    () => buildTimeline({ messages, events, live, statusOverrides }),
    [messages, events, live, statusOverrides],
  )

  // TanStack Virtual intentionally exposes non-memoizable functions.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 96,
    overscan: 6,
    getItemKey: (index) => rows[index]?.key ?? index,
    paddingStart: 16,
    paddingEnd: 20,
  })

  const jumpToLatest = (smooth = false) => {
    const element = scrollRef.current
    if (!element) return
    // An older page may still be in flight; it must not restore the reading
    // anchor after the user explicitly asked to jump back to the latest.
    anchorRef.current = null
    atBottomRef.current = true
    setAtBottom(true)
    setHasNew(false)
    if (smooth) smoothUntilRef.current = Date.now() + 500
    element.scrollTo({ top: element.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  }

  const handleScroll = () => {
    const element = scrollRef.current
    if (!element) return
    if (Date.now() < smoothUntilRef.current) return
    const stick = element.scrollHeight - element.scrollTop - element.clientHeight <= 80
    if (stick !== atBottomRef.current) {
      atBottomRef.current = stick
      setAtBottom(stick)
      if (stick) setHasNew(false)
    }
    if (stick) setHasNew(false)
    if (
      element.scrollTop < 120 &&
      hasOlderRef.current &&
      !fetchingOlderRef.current &&
      !requestedOlderRef.current
    ) {
      requestedOlderRef.current = true
      anchorRef.current = { height: element.scrollHeight, scrollTop: element.scrollTop }
      onLoadOlder()
    }
  }

  useEffect(() => {
    if (!isFetchingOlder) requestedOlderRef.current = false
  }, [isFetchingOlder])

  // Keep the reading anchor stable when an older page is prepended, and follow
  // the tail only when the user was already at the bottom.
  useLayoutEffect(() => {
    const element = scrollRef.current
    if (!element) return
    const firstKey = rows[0]?.key ?? null
    const grew = rows.length > prevCountRef.current
    const prepended = prevCountRef.current > 0 && firstKey !== prevFirstKeyRef.current

    if (prepended) {
      const anchor = anchorRef.current
      anchorRef.current = null
      if (anchor && !atBottomRef.current) {
        const delta = element.scrollHeight - anchor.height
        if (delta > 0) element.scrollTop = anchor.scrollTop + delta
      } else if (atBottomRef.current) {
        requestAnimationFrame(() => {
          const current = scrollRef.current
          if (current && atBottomRef.current) current.scrollTop = current.scrollHeight
        })
      }
    } else if (grew && atBottomRef.current) {
      requestAnimationFrame(() => {
        const current = scrollRef.current
        if (current && atBottomRef.current) current.scrollTop = current.scrollHeight
      })
    } else if (grew && prevCountRef.current > 0) {
      setHasNew(true)
    }

    if (prevCountRef.current === 0 && rows.length > 0) {
      requestAnimationFrame(() => {
        const current = scrollRef.current
        if (current) current.scrollTop = current.scrollHeight
      })
    }

    prevCountRef.current = rows.length
    prevFirstKeyRef.current = firstKey
  }, [rows])

  // Streaming deltas grow the last row without changing the row count.
  useEffect(() => {
    if (atBottomRef.current) {
      const frame = requestAnimationFrame(() => {
        const element = scrollRef.current
        if (element && atBottomRef.current) element.scrollTop = element.scrollHeight
      })
      return () => cancelAnimationFrame(frame)
    }
    if (live?.running) setHasNew(true)
    return undefined
  }, [live?.text, live?.running])

  const renderRow = (row: TimelineRow) => {
    if (row.kind === 'message') {
      return (
        <TimelineMessage
          row={row.message}
          statusOverride={row.message.message ? statusOverrides[row.message.message.message_id] : undefined}
          onOpen={onOpenMessage}
        />
      )
    }
    if (row.kind === 'tool') return <ToolEventCard tool={row.tool} />
    if (row.kind === 'diff') return <FileChangeCard diff={row.diff} />
    return <TestResultCard test={row.test} />
  }

  return (
    <div className="relative h-full min-h-0">
      {isLoading && rows.length === 0 ? (
        <LoadingBlock label={t('common.loading')} className="h-full" />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={<MessageSquare />}
          title={t('chat.empty.timeline')}
          hint={t('chat.empty.detail')}
          className="h-full"
        />
      ) : (
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          className="h-full overflow-y-auto overscroll-contain"
          aria-label={t('chat.timeline')}
          data-testid="message-timeline"
        >
          <div
            className="relative w-full"
            style={{ height: `${virtualizer.getTotalSize()}px` }}
          >
            {virtualizer.getVirtualItems().map((item) => {
              const row = rows[item.index]
              return (
                <div
                  key={row.key}
                  data-index={item.index}
                  ref={virtualizer.measureElement}
                  className="absolute left-0 top-0 w-full"
                  style={{ transform: `translateY(${item.start}px)` }}
                >
                  <div className="mx-auto w-full max-w-[880px] px-5 pb-2.5">
                    {renderRow(row)}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {isFetchingOlder ? (
        <div className="pointer-events-none absolute left-1/2 top-3 flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-border bg-surface-raised px-2.5 py-1 text-[10px] text-fg-muted shadow-[var(--shadow-1)]">
          <Loader2 size={11} className="animate-spin" />
          {t('chat.loadingOlder')}
        </div>
      ) : null}

      {!atBottom ? (
        <div className="absolute bottom-4 left-1/2 -translate-x-1/2">
          <button
            type="button"
            onClick={() => jumpToLatest(true)}
            className="flex items-center gap-1.5 rounded-full border border-border bg-surface-raised px-3 py-1.5 text-[11px] font-medium text-fg shadow-[var(--shadow-1)] transition-colors hover:border-border-strong hover:bg-surface-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)]"
          >
            <ArrowDown size={12} />
            {hasNew ? t('chat.newMessages') : t('chat.backToLatest')}
          </button>
        </div>
      ) : null}
    </div>
  )
}

function TimelineMessage({
  row,
  statusOverride,
  onOpen,
}: {
  row: MessageRowData
  statusOverride?: MessageStatusEntry
  onOpen: (message: UnifiedMessage) => void
}) {
  const t = useT()
  const status = statusOverride?.status ?? row.status
  const showStatus = !row.live && status !== 'created' && status !== 'unknown'
  const time = row.createdAt ? formatTime(row.createdAt, true) : ''

  return (
    <div className={cn('flex', row.isUser ? 'justify-end' : 'justify-start')}>
      <div
        className={cn(
          'min-w-0 max-w-[min(780px,100%)] rounded-xl border px-3.5 py-2.5',
          row.isUser
            ? 'border-border bg-surface-2'
            : row.live
              ? 'border-accent-border bg-surface-1 shadow-[0_0_0_1px_var(--accent-border)]'
              : 'border-border bg-surface-1/60',
        )}
        data-message-id={row.message?.message_id}
        data-live={row.live ? 'true' : undefined}
      >
        <div className="mb-1.5 flex items-center gap-1.5">
          {row.isUser ? (
            <User size={13} className="shrink-0 text-fg-muted" />
          ) : (
            <Bot size={13} className={cn('shrink-0', row.live ? 'text-accent' : 'text-fg-muted')} />
          )}
          <span className="text-[11px] font-semibold text-fg-muted">
            {row.isUser ? t('chat.sender.user') : t('chat.sender.agent')}
          </span>
          {row.live && row.running ? (
            <span className="flex items-center gap-1 text-[10px] text-accent">
              <span className="size-1.5 animate-pulse rounded-full bg-accent" />
              {t('chat.streaming')}
            </span>
          ) : null}
          {showStatus ? (
            <Badge variant={messageStatusTone(status)}>{t(messageStatusKey(status))}</Badge>
          ) : null}
          <span className="ml-auto shrink-0 text-[10px] tabular-nums text-fg-subtle">{time}</span>
          {row.message && !row.live ? (
            <button
              type="button"
              onClick={() => onOpen(row.message as UnifiedMessage)}
              aria-label={t('chat.messageDetail')}
              className="flex size-5 shrink-0 items-center justify-center rounded text-fg-subtle transition-colors hover:bg-surface-3 hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)]"
            >
              <Info size={12} />
            </button>
          ) : null}
        </div>
        {row.content.trim() ? (
          <MarkdownMessage text={row.content} />
        ) : row.running ? (
          <div className="flex items-center gap-2 py-0.5 text-[var(--font-size-sm)] text-fg-muted">
            <span className="size-1.5 animate-pulse rounded-full bg-accent" />
            {t('chat.thinking')}
          </div>
        ) : null}
      </div>
    </div>
  )
}
