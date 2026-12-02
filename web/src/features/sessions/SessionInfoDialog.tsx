import {
  Archive,
  ArchiveRestore,
  Copy,
  FolderOpen,
  Info,
  RefreshCw,
  ScrollText,
  ShieldCheck,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import {
  qk,
  useSessionContext,
  useSessionDetail,
  useSessionPermissions,
} from '../../api/queries'
import { useT } from '../../lib/i18n'
import { cn, copyText, formatDateTime, isRunningStatus } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import { Badge, toneForStatus } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Checkbox } from '../../components/ui/checkbox'
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../../components/ui/dialog'
import { Input } from '../../components/ui/input'
import { SectionTitle } from '../../components/ui/page'
import { Switch } from '../../components/ui/switch'
import { PERMISSION_KEYS, permissionLabelKey } from './permission-meta'

export function SessionInfoDialog({
  sessionId,
  open,
  onOpenChange,
}: {
  sessionId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const stored = useAppStore((state) =>
    state.sessions.find((item) => item.id === sessionId),
  )
  const detail = useSessionDetail(sessionId)
  const permissions = useSessionPermissions(sessionId)
  const context = useSessionContext(sessionId)
  const openDialog = useAppStore((state) => state.openDialog)
  const pushToast = useAppStore((state) => state.pushToast)

  const session = detail.data ?? stored ?? null
  const [name, setName] = useState(session?.name ?? '')
  const [busy, setBusy] = useState<string | null>(null)
  const [restoreSubscriptions, setRestoreSubscriptions] = useState(false)

  const activePermissions = session?.permissions ?? context.data?.permissions ?? {}
  const grants = permissions.data?.grants ?? []
  const supervisor = context.data?.supervisor ?? null
  const latestError = context.data?.latest_error ?? null
  const running = isRunningStatus(session?.status)

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.session(sessionId) }),
      queryClient.invalidateQueries({ queryKey: qk.context(sessionId) }),
      queryClient.invalidateQueries({ queryKey: qk.permissions(sessionId) }),
      queryClient.invalidateQueries({ queryKey: ['sessions'] }),
    ])
  }

  const run = async (action: string, task: () => Promise<unknown>, done: string) => {
    setBusy(action)
    try {
      await task()
      await refresh()
      pushToast({ kind: 'success', title: done })
    } catch (error) {
      pushToast({
        kind: 'error',
        title: t('toast.failed'),
        detail: error instanceof Error ? error.message : String(error),
      })
    } finally {
      setBusy(null)
    }
  }

  const rename = async () => {
    const next = name.trim()
    if (!session) return
    if (!next) {
      pushToast({ kind: 'warning', title: t('session.info.nameRequired') })
      return
    }
    if (next === session.name) {
      pushToast({ kind: 'info', title: t('session.info.unchanged') })
      return
    }
    await run('rename', () => api.updateSession(session.id, { name: next }), t('toast.saved'))
  }

  const toggleMemory = (enabled: boolean) => {
    if (!session) return
    void run(
      'memory',
      () => api.updateSession(session.id, { memory_enabled: enabled }),
      enabled ? t('session.memoryOn') : t('session.memoryOff'),
    )
  }

  const archive = () => {
    if (!session) return
    void run(
      'archive',
      session.archived
        ? () => api.unarchiveSession(session.id, restoreSubscriptions)
        : () => api.archiveSession(session.id),
      session.archived ? t('session.unarchive') : t('session.archive'),
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(660px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Info size={17} className="text-accent" />
            {t('session.info')}
          </DialogTitle>
          <DialogDescription className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[11px]">{sessionId}</span>
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded px-1 text-[11px] text-fg-subtle hover:bg-surface-2 hover:text-fg"
              onClick={() => {
                void copyText(sessionId)
                pushToast({ kind: 'success', title: t('toast.copied') })
              }}
            >
              <Copy size={11} /> {t('common.copy')}
            </button>
            {session?.archived ? <Badge variant="warning">{t('session.archived')}</Badge> : null}
            {running ? <Badge variant="accent">{t('status.running')}</Badge> : null}
          </DialogDescription>
        </DialogHeader>

        <DialogBody className="flex flex-col gap-4">
          <section className="flex flex-col gap-2">
            <SectionTitle hint={t('session.info.nameHint')}>{t('session.info.name')}</SectionTitle>
            <div className="flex items-center gap-2">
              <Input
                value={name}
                onChange={(event) => setName(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') void rename()
                }}
                aria-label={t('session.info.name')}
              />
              <Button onClick={() => void rename()} disabled={busy === 'rename'}>
                {busy === 'rename' ? t('common.saving') : t('common.save')}
              </Button>
            </div>
          </section>

          <section className="flex flex-col gap-2">
            <SectionTitle hint={t('session.info.realData')}>{t('session.info.overview')}</SectionTitle>
            <div className="grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2">
              <Fact label={t('session.info.status')}>
                {session ? (
                  <Badge variant={toneForStatus(session.status)}>
                    {t(`status.${session.status || 'idle'}`)}
                  </Badge>
                ) : (
                  '—'
                )}
              </Fact>
              <Fact label={t('session.info.adapter')}>{session?.adapter_type ?? '—'}</Fact>
              <Fact label={t('dialog.newSession.model')}>
                {session?.model_snapshot?.display_name ??
                  session?.model_snapshot?.model_id ??
                  session?.model_config_id ??
                  '—'}
              </Fact>
              <Fact label={t('dialog.newSession.agent')}>{session?.agent_id ?? '—'}</Fact>
              <Fact label={t('session.info.created')}>{formatDateTime(session?.created_at)}</Fact>
              <Fact label={t('session.info.updated')}>{formatDateTime(session?.updated_at)}</Fact>
              <Fact label={t('session.info.pending')}>
                {context.data?.pending != null ? String(context.data.pending) : '—'}
              </Fact>
              <Fact label={t('session.info.supervisor')}>
                {supervisor
                  ? String(supervisor.name ?? supervisor.display_name ?? supervisor.id ?? '—')
                  : t('session.info.noSupervisor')}
              </Fact>
            </div>
            <button
              type="button"
              onClick={() => openDialog('workspace-picker', { sessionId })}
              className="flex items-center gap-2 rounded-lg border border-border bg-surface-2 px-3 py-2 text-left transition-colors hover:border-border-strong hover:bg-surface-3"
            >
              <FolderOpen size={13} className="shrink-0 text-fg-subtle" />
              <span className="min-w-0 flex-1 truncate text-[var(--font-size-sm)] text-fg-muted">
                {session?.workspace_path ?? t('session.workspaceMissing')}
              </span>
              <span className="shrink-0 text-[11px] text-accent">{t('session.info.changeWorkspace')}</span>
            </button>
            <div className="flex items-center justify-between rounded-lg border border-border bg-surface-2 px-3 py-2">
              <div>
                <div className="text-[var(--font-size-sm)] font-medium text-fg">
                  {t('session.info.memory')}
                </div>
                <div className="text-[11px] text-fg-subtle">{t('session.info.memoryHint')}</div>
              </div>
              <Switch
                checked={session?.memory_enabled === true}
                disabled={!session || busy === 'memory'}
                onCheckedChange={toggleMemory}
                aria-label={t('session.info.memory')}
              />
            </div>
          </section>

          <section className="flex flex-col gap-2">
            <SectionTitle
              hint={`${grants.length} ${t('session.info.grantRecords')}`}
              actions={
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => openDialog('permissions', { sessionId })}
                >
                  <ShieldCheck /> {t('session.permissions')}
                </Button>
              }
            >
              {t('inspector.tab.permissions')}
            </SectionTitle>
            <div className="flex flex-wrap gap-1.5">
              {PERMISSION_KEYS.map((key) => (
                <Badge
                  key={key}
                  variant={activePermissions[key] ? 'success' : 'outline'}
                  className={cn(!activePermissions[key] && 'opacity-60')}
                >
                  {t(permissionLabelKey(key))}
                </Badge>
              ))}
            </div>
          </section>

          {latestError ? (
            <section className="rounded-lg border border-danger/35 bg-danger-dim px-3 py-2.5">
              <div className="flex items-start gap-2">
                <ScrollText size={14} className="mt-0.5 shrink-0 text-danger" />
                <div className="min-w-0 flex-1">
                  <div className="text-[var(--font-size-sm)] font-medium text-fg">
                    {t('session.info.latestError')}
                  </div>
                  <div className="mt-0.5 break-words text-[11px] text-fg-muted">
                    {latestError.message}
                  </div>
                </div>
                {latestError.trace_id ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      openDialog('diagnostics', { traceId: latestError.trace_id })
                    }
                  >
                    {t('chat.error.trace')}
                  </Button>
                ) : null}
              </div>
            </section>
          ) : null}
        </DialogBody>

        <DialogFooter className="justify-between">
          <div className="flex items-center gap-2">
            {session?.archived ? (
              <label className="flex items-center gap-2 text-[11px] text-fg-muted">
                <Checkbox
                  checked={restoreSubscriptions}
                  onCheckedChange={(value) => setRestoreSubscriptions(value === true)}
                />
                {t('session.info.restoreSubscriptions')}
              </label>
            ) : null}
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={() => void refresh()} disabled={Boolean(busy)}>
              <RefreshCw /> {t('common.refresh')}
            </Button>
            <Button
              variant={session?.archived ? 'secondary' : 'outline'}
              onClick={archive}
              disabled={!session || Boolean(busy)}
            >
              {session?.archived ? <ArchiveRestore /> : <Archive />}
              {session?.archived ? t('session.unarchive') : t('session.archive')}
            </Button>
            <Button onClick={() => onOpenChange(false)}>{t('common.close')}</Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 bg-surface-2 px-3 py-2">
      <span className="text-[10px] uppercase tracking-[0.12em] text-fg-subtle">{label}</span>
      <span className="truncate text-[var(--font-size-sm)] text-fg-muted">{children}</span>
    </div>
  )
}
