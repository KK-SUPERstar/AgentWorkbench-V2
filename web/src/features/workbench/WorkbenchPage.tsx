import { Activity, AlertTriangle, ArrowRight, Copy, FolderOpen, RefreshCw, ScrollText, Sparkles } from 'lucide-react'
import { useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { useSessionContext, useSessionEvents } from '../../api/queries'
import type { Json } from '../../api/types'
import { useT } from '../../lib/i18n'
import { cn, copyText, formatTime, isRunningStatus, shortId } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { EmptyState } from '../../components/ui/empty-state'
import { LoadingBlock } from '../../components/ui/spinner'
import { Composer } from './Composer'
import { InspectorPanel } from './InspectorPanel'

export function WorkbenchPage() {
  const t = useT()
  const navigate = useNavigate()
  const params = useParams()
  const queryClient = useQueryClient()
  const sessions = useAppStore((state) => state.sessions)
  const selectedId = useAppStore((state) => state.selectedSessionId)
  const selectSession = useAppStore((state) => state.selectSession)
  const inspectorVisible = useAppStore((state) => state.prefs.inspectorVisible)
  const live = useAppStore((state) => (selectedId ? state.live[selectedId] : undefined))
  const storedError = useAppStore((state) => (selectedId ? state.errors[selectedId] : undefined))
  const workspacePrompt = useAppStore((state) => state.workspacePrompt)
  const setWorkspacePrompt = useAppStore((state) => state.setWorkspacePrompt)
  const openDialog = useAppStore((state) => state.openDialog)
  const pushToast = useAppStore((state) => state.pushToast)

  const routeId = params.sessionId ?? null
  useEffect(() => {
    if (routeId && routeId !== selectedId) selectSession(routeId)
  }, [routeId, selectedId, selectSession])

  const activeId = routeId ?? selectedId
  const session = sessions.find((item) => item.id === activeId) ?? null
  const context = useSessionContext(activeId)
  const events = useSessionEvents(activeId, 80)
  const error = storedError ?? context.data?.latest_error ?? null
  const running = isRunningStatus(session?.status) || Boolean(live?.running)
  const requireWorkspace = workspacePrompt?.sessionId === activeId

  const retry = async () => {
    if (!activeId) return
    try {
      await api.retryTurn(activeId, error?.turn_id)
      await queryClient.invalidateQueries({ queryKey: ['errors', activeId] })
      await queryClient.invalidateQueries({ queryKey: ['sessions'] })
      pushToast({ kind: 'info', title: '已重试' })
    } catch (err) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${err}` })
    }
  }

  const continueTurn = async () => {
    if (!activeId) return
    try {
      await api.continueTurn(activeId)
      pushToast({ kind: 'info', title: '已继续' })
    } catch (err) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${err}` })
    }
  }

  if (!activeId) {
    return (
      <div className="flex h-full items-center justify-center px-6">
        <div className="max-w-[420px] text-center">
          <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-xl border border-[var(--accent-border)] bg-accent-dim text-accent">
            <Sparkles size={22} />
          </div>
          <h2 className="text-[var(--font-size-xl)] font-semibold text-fg">{t('chat.empty.title')}</h2>
          <p className="mt-1.5 text-[var(--font-size-sm)] leading-relaxed text-fg-muted">
            {t('chat.empty.hint')}
          </p>
          <div className="mt-4 flex items-center justify-center gap-2">
            <Button onClick={() => openDialog('new-session')}>{t('session.new')}</Button>
            <Button variant="ghost" onClick={() => navigate('/groups')}>
              {t('nav.groups')} <ArrowRight />
            </Button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[880px] px-6 py-5">
            {!session && !context.data ? (
              <LoadingBlock label={t('common.loading')} />
            ) : (
              <div className="flex flex-col gap-4">
                {requireWorkspace ? (
                  <div className="flex items-start gap-2 rounded-lg border border-warning/35 bg-warning-dim px-3 py-2.5">
                    <FolderOpen size={15} className="mt-0.5 shrink-0 text-warning" />
                    <div className="min-w-0 flex-1">
                      <div className="text-[var(--font-size-sm)] font-medium text-fg">
                        {t('session.workspaceRequired')}
                      </div>
                      <div className="mt-0.5 text-[11px] text-fg-muted">
                        未设置工作区时，文件与命令工具会拒绝执行。
                      </div>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => openDialog('workspace-picker', { sessionId: activeId })}
                    >
                      {t('session.selectWorkspace')}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setWorkspacePrompt(null)}>
                      {t('common.close')}
                    </Button>
                  </div>
                ) : null}

                {error ? (
                  <div className="rounded-lg border border-danger/35 bg-danger-dim px-3.5 py-3">
                    <div className="flex items-start gap-2">
                      <AlertTriangle size={15} className="mt-0.5 shrink-0 text-danger" />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[var(--font-size-sm)] font-semibold text-fg">
                            {t('chat.error.title')}
                          </span>
                          {error.code ? <Badge variant="danger">{error.code}</Badge> : null}
                          {error.category ? <Badge variant="outline">{error.category}</Badge> : null}
                        </div>
                        <div className="mt-1 whitespace-pre-wrap break-words text-[var(--font-size-sm)] leading-relaxed text-fg-muted">
                          {error.message}
                        </div>
                        {error.trace_id ? (
                          <button
                            type="button"
                            className="mt-1.5 inline-flex items-center gap-1 font-mono text-[10px] text-fg-subtle hover:text-fg"
                            onClick={() => {
                              void copyText(error.trace_id ?? '')
                              pushToast({ kind: 'success', title: t('toast.copied'), detail: error.trace_id })
                            }}
                          >
                            <Copy size={10} /> trace {error.trace_id}
                          </button>
                        ) : null}
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <Button size="sm" variant="secondary" onClick={() => void retry()}>
                          <RefreshCw /> {t('chat.error.retry')}
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => void continueTurn()}>
                          {t('chat.error.continue')}
                        </Button>
                        {error.trace_id ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() =>
                              openDialog('diagnostics', { traceId: error.trace_id })
                            }
                          >
                            <ScrollText /> {t('chat.error.trace')}
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ) : null}

                {live ? (
                  <section className="panel p-4">
                    <div className="mb-2 flex items-center gap-2">
                      <span
                        className={cn(
                          'size-1.5 rounded-full',
                          live.running ? 'bg-accent pulse-live' : 'bg-fg-subtle',
                        )}
                      />
                      <span className="text-[var(--font-size-sm)] font-medium text-fg">
                        {live.running ? t('chat.streaming') : t(`status.${live.status}`)}
                      </span>
                      {live.turnId ? (
                        <span className="font-mono text-[10px] text-fg-subtle">{shortId(live.turnId, 10)}</span>
                      ) : null}
                      <span className="ml-auto text-[10px] text-fg-subtle">
                        {formatTime(new Date(live.startedAt).toISOString(), true)}
                      </span>
                    </div>
                    {live.text ? (
                      <div className="md-body whitespace-pre-wrap text-fg">{live.text}</div>
                    ) : (
                      <div className="flex items-center gap-2 py-1 text-[var(--font-size-sm)] text-fg-muted">
                        <Activity size={13} className="animate-pulse text-accent" />
                        {t('chat.thinking')}
                      </div>
                    )}
                    {live.tools.length > 0 ? (
                      <div className="mt-3 flex flex-wrap items-center gap-1.5">
                        <Badge variant="accent">{live.tools.length} tools</Badge>
                        {live.tools.slice(-4).map((tool) => (
                          <Badge key={tool.callId} variant="outline">
                            {tool.name}
                          </Badge>
                        ))}
                      </div>
                    ) : null}
                  </section>
                ) : null}

                <section className="panel overflow-hidden">
                  <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <Activity size={13} className="text-fg-subtle" />
                      <span className="text-[var(--font-size-sm)] font-medium text-fg">执行事件</span>
                      <span className="text-[10px] text-fg-subtle">最新 80 条</span>
                    </div>
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      onClick={() => void queryClient.invalidateQueries({ queryKey: ['events', activeId] })}
                      aria-label={t('common.refresh')}
                    >
                      <RefreshCw />
                    </Button>
                  </div>
                  {events.isLoading ? (
                    <LoadingBlock />
                  ) : (events.data ?? []).length === 0 ? (
                    <EmptyState
                      icon={<Activity />}
                      title="还没有执行事件"
                      hint="发送一条消息后，轮次、工具调用与状态变化会实时出现在这里。"
                    />
                  ) : (
                    <div className="max-h-[420px] overflow-y-auto">
                      {(events.data ?? [])
                        .slice()
                        .reverse()
                        .map((event, index) => (
                          <EventRow key={`${String(event.kind)}-${index}`} event={event} />
                        ))}
                    </div>
                  )}
                </section>

                <div className="flex items-center gap-2 pb-1 text-[10px] text-fg-subtle">
                  <span className="font-mono">{session?.id ?? activeId}</span>
                  <span>·</span>
                  <span>{session?.workspace_path ?? t('session.workspaceMissing')}</span>
                  {context.data?.pending ? (
                    <>
                      <span>·</span>
                      <span className="text-info">{t('chat.meta.pending')} {context.data.pending}</span>
                    </>
                  ) : null}
                </div>
              </div>
            )}
          </div>
        </div>
        <Composer sessionId={activeId} running={running} />
      </div>
      {inspectorVisible ? <InspectorPanel sessionId={activeId} live={live} /> : null}
    </div>
  )
}

function EventRow({ event }: { event: Json }) {
  const kind = String(event.kind ?? 'event')
  const data = (event.data ?? {}) as Json
  const at = String(event.created_at ?? event.occurred_at ?? '')
  const tone = kind.includes('error')
    ? 'danger'
    : kind.includes('status')
      ? 'info'
      : kind.startsWith('tool')
        ? 'accent'
        : 'neutral'
  return (
    <div className="flex items-start gap-2.5 border-b border-border/60 px-4 py-2 last:border-0">
      <Badge variant={tone}>{kind}</Badge>
      <div className="min-w-0 flex-1 truncate text-[11px] text-fg-muted" title={summarize(kind, data)}>
        {summarize(kind, data)}
      </div>
      <span className="shrink-0 text-[10px] tabular-nums text-fg-subtle">{formatTime(at, true)}</span>
    </div>
  )
}

function summarize(kind: string, data: Json): string {
  if (kind === 'assistant_delta') return String(data.text ?? '').slice(0, 120) || '流式增量'
  if (kind === 'assistant_done') return String(data.text ?? '').slice(0, 120) || '生成完成'
  if (kind === 'tool_call' || kind === 'tool_result') {
    const tool = (data.tool_call ?? {}) as Json
    return `${String(tool.tool_name ?? 'tool')} · ${String(tool.status ?? '')}`
  }
  if (kind === 'turn_error') return String(data.message ?? data.error ?? '轮次失败')
  if (kind === 'session_status') return String(data.status ?? '')
  if (kind.startsWith('message.')) return `${String(data.message_id ?? '')} ${String(data.status ?? '')}`
  if (kind === 'task') return String(data.status ?? data.task_id ?? '')
  if (kind === 'group') return String(data.status ?? '')
  const text = JSON.stringify(data)
  return text === '{}' ? kind : text.slice(0, 160)
}
