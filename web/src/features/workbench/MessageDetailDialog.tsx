import { AlertTriangle, RefreshCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { qk } from '../../api/queries'
import type { Delivery, Message, UnifiedMessage } from '../../api/types'
import { useT } from '../../lib/i18n'
import { formatDateTime, shortId } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../../components/ui/dialog'
import { EmptyState } from '../../components/ui/empty-state'
import { LoadingBlock } from '../../components/ui/spinner'
import { MarkdownMessage } from './MarkdownMessage'
import { deliveryStatusKey, messageStatusKey, messageStatusTone } from './timeline'

function toUnified(value: UnifiedMessage | Message | null | undefined): UnifiedMessage | null {
  if (!value) return null
  const record = value as unknown as Record<string, unknown>
  const messageId = String(record.message_id ?? record.id ?? '')
  if (!messageId) return null
  return {
    message_id: messageId,
    conversation_id: String(record.conversation_id ?? ''),
    conversation_type: (record.conversation_type as string | undefined) ?? 'direct',
    sequence: typeof record.sequence === 'number' ? record.sequence : undefined,
    sender_id: (record.sender_id as string | null | undefined) ?? null,
    sender_type:
      (record.sender_type as string | null | undefined) ??
      (record.role === 'user' ? 'user' : 'agent'),
    content: String(record.content ?? ''),
    source_session_id: (record.source_session_id as string | null | undefined) ?? null,
    source_turn_id: (record.source_turn_id as string | null | undefined) ?? null,
    delivery_id: (record.delivery_id as string | null | undefined) ?? null,
    target_session_id: (record.target_session_id as string | null | undefined) ?? null,
    causation_id: (record.causation_id as string | null | undefined) ?? null,
    client_message_id: (record.client_message_id as string | null | undefined) ?? null,
    status: (record.status as string | undefined) ?? 'created',
    metadata: (record.metadata as Record<string, unknown> | undefined) ?? {},
    created_at: (record.created_at as string | null | undefined) ?? null,
  }
}

export function MessageDetailDialog({
  message,
  open,
  onOpenChange,
}: {
  message: UnifiedMessage | null
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const [retrying, setRetrying] = useState(false)
  const messageId = message?.message_id ?? ''

  const detail = useQuery({
    queryKey: qk.messageDetail(messageId),
    queryFn: () => api.messageDetail(messageId),
    enabled: open && Boolean(messageId),
    staleTime: 2_000,
  })

  const resolved = toUnified(detail.data?.message) ?? message
  const deliveries = (detail.data?.deliveries ?? []) as Delivery[]
  const retryable = deliveries.filter((item) =>
    ['failed', 'uncertain'].includes(item.status),
  )
  const metadataText = resolved?.metadata ? JSON.stringify(resolved.metadata, null, 2) : ''

  const retry = async () => {
    if (!resolved || retryable.length === 0) return
    setRetrying(true)
    try {
      const result = await api.retryMessage(resolved.message_id)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.messageDetail(resolved.message_id) }),
        queryClient.invalidateQueries({ queryKey: qk.messages(resolved.conversation_id) }),
        queryClient.invalidateQueries({ queryKey: ['sessions'] }),
      ])
      pushToast({
        kind: 'success',
        title: t('chat.message.retried'),
        detail: JSON.stringify(result),
      })
    } catch (error) {
      pushToast({
        kind: 'error',
        title: t('toast.failed'),
        detail: error instanceof Error ? error.message : String(error),
      })
    } finally {
      setRetrying(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(720px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle>{t('chat.message.detail')}</DialogTitle>
          <DialogDescription className="font-mono text-[11px]">
            {resolved?.message_id ?? messageId}
          </DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-4">
          {detail.isLoading ? <LoadingBlock /> : null}
          {detail.error ? (
            <div className="flex items-start gap-2 rounded-lg border border-danger/35 bg-danger-dim px-3 py-2 text-[var(--font-size-sm)] text-fg-muted">
              <AlertTriangle size={14} className="mt-0.5 shrink-0 text-danger" />
              {detail.error instanceof Error ? detail.error.message : String(detail.error)}
            </div>
          ) : null}

          {resolved ? (
            <>
              <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-lg border border-border bg-surface-2 px-3 py-2.5 text-[11px] sm:grid-cols-3">
                <Meta label={t('chat.message.status')}>
                  <Badge variant={messageStatusTone(resolved.status)}>
                    {t(messageStatusKey(resolved.status))}
                  </Badge>
                </Meta>
                <Meta label={t('chat.message.sender')}>
                  {resolved.sender_type === 'user' ? t('chat.sender.user') : t('chat.sender.agent')}
                </Meta>
                <Meta label={t('chat.message.sequence')}>
                  <span className="tabular-nums">{resolved.sequence ?? '—'}</span>
                </Meta>
                <Meta label={t('chat.message.conversation')}>
                  <span className="font-mono">{resolved.conversation_id || '—'}</span>
                </Meta>
                <Meta label={t('chat.message.turn')}>
                  <span className="font-mono">{shortId(resolved.source_turn_id, 12) || '—'}</span>
                </Meta>
                <Meta label={t('chat.message.created')}>
                  {resolved.created_at ? formatDateTime(resolved.created_at) : '—'}
                </Meta>
              </div>

              <section className="rounded-lg border border-border bg-surface-1 px-3 py-2.5">
                <div className="md-body">
                  <MarkdownMessage text={resolved.content ?? ''} />
                </div>
              </section>

              <section className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <span className="text-[var(--font-size-sm)] font-medium text-fg">
                    {t('chat.message.deliveries')}
                  </span>
                  <span className="text-[10px] text-fg-subtle">{deliveries.length}</span>
                </div>
                {deliveries.length === 0 ? (
                  <EmptyState compact title={t('chat.message.noDeliveries')} />
                ) : (
                  <div className="overflow-hidden rounded-lg border border-border">
                    <div className="grid grid-cols-[1fr_auto_auto_auto] gap-2 border-b border-border bg-surface-2 px-3 py-1.5 text-[10px] uppercase tracking-[0.1em] text-fg-subtle">
                      <span>{t('chat.message.target')}</span>
                      <span>{t('chat.message.status')}</span>
                      <span className="text-right">{t('chat.message.attempts')}</span>
                      <span className="text-right">{t('chat.message.updated')}</span>
                    </div>
                    <div className="max-h-52 overflow-y-auto">
                      {deliveries.map((delivery) => (
                        <div
                          key={delivery.delivery_id}
                          className="grid grid-cols-[1fr_auto_auto_auto] items-center gap-2 border-b border-border/60 px-3 py-1.5 text-[11px] last:border-0"
                        >
                          <span className="min-w-0">
                            <span className="block truncate font-mono text-fg-muted">
                              {delivery.target_session_id}
                            </span>
                            {delivery.last_error ? (
                              <span className="block truncate text-[10px] text-danger" title={delivery.last_error}>
                                {delivery.last_error}
                              </span>
                            ) : null}
                          </span>
                          <Badge variant={messageStatusTone(delivery.status)}>
                            {t(deliveryStatusKey(delivery.status))}
                          </Badge>
                          <span className="text-right tabular-nums text-fg-subtle">
                            {delivery.attempts ?? 0}
                          </span>
                          <span className="text-right tabular-nums text-[10px] text-fg-subtle">
                            {delivery.updated_at ? formatDateTime(delivery.updated_at) : '—'}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>

              {metadataText && metadataText !== '{}' ? (
                <section className="flex flex-col gap-1.5">
                  <span className="text-[var(--font-size-sm)] font-medium text-fg">
                    {t('chat.message.metadata')}
                  </span>
                  <pre className="max-h-52 overflow-auto rounded-lg border border-border bg-surface-2 px-3 py-2 font-mono text-[11px] leading-relaxed text-fg-muted">
                    {metadataText}
                  </pre>
                </section>
              ) : null}
            </>
          ) : null}
        </DialogBody>
        <DialogFooter>
          {retryable.length > 0 ? (
            <Button variant="secondary" onClick={() => void retry()} disabled={retrying}>
              <RefreshCw className={retrying ? 'animate-spin' : undefined} />
              {retrying ? t('chat.message.retrying') : t('chat.message.retry')}
            </Button>
          ) : null}
          <Button onClick={() => onOpenChange(false)}>{t('common.close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-[10px] text-fg-subtle">{label}</div>
      <div className="mt-0.5 truncate text-fg-muted">{children}</div>
    </div>
  )
}
