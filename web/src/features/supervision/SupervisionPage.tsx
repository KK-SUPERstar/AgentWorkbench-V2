import { useMemo, useState } from 'react'
import { MessageSquare, Plus, Trash2 } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import {
  qk,
  useAllAlerts,
  useModels,
  useSupervisorAlerts,
  useSupervisors,
  useSessions,
  useDigest,
} from '../../api/queries'
import type { Supervisor } from '../../api/types'
import { useT } from '../../lib/i18n'
import { cn } from '../../lib/utils'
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
import { Field, Input, Textarea } from '../../components/ui/input'
import { Checkbox } from '../../components/ui/checkbox'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../../components/ui/select'
import { ConfirmDialog } from '../groups/ConfirmDialog'

export function SupervisionPage() {
  const t = useT()
  const supervisors = useSupervisors()
  const alerts = useAllAlerts()
  const models = useModels(true)
  const sessions = useSessions(true)
  const queryClient = useQueryClient()

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [levelFilter, setLevelFilter] = useState<'all' | 'warn' | 'error'>('all')
  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<Supervisor | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<Supervisor | null>(null)
  const [askOpen, setAskOpen] = useState<Supervisor | null>(null)

  const rows = useMemo(() => supervisors.data ?? [], [supervisors.data])
  const allAlerts = useMemo(() => alerts.data ?? [], [alerts.data])
  const modelOptions = models.data ?? []
  const sessionsById = useMemo(
    () => new Map(sessions.data?.map((session) => [session.id, session.name]) ?? []),
    [sessions.data],
  )

  const selected = useMemo(
    () => rows.find((row) => row.id === selectedId) ?? null,
    [rows, selectedId],
  )
  const digest = useDigest(selectedId)
  const ownAlerts = useSupervisorAlerts(selectedId)

  const sessionName = (id: string | null | undefined) => (id ? sessionsById.get(id) ?? id : '—')

  const alertLevel = (alert: Record<string, unknown>) =>
    String(alert.severity ?? alert.level ?? 'info')
  const visibleAlerts = useMemo(
    () =>
      (levelFilter === 'all' ? allAlerts : allAlerts.filter((alert) => {
        const level = alertLevel(alert)
        if (levelFilter === 'warn') return level === 'warn' || level === 'warning'
        return level === 'error' || level === 'critical'
      })) as Array<Record<string, unknown>>,
    [allAlerts, levelFilter],
  )
  const levelCounts = useMemo(
    () => ({
      all: allAlerts.length,
      warn: allAlerts.filter((a) => ['warn', 'warning'].includes(alertLevel(a))).length,
      error: allAlerts.filter((a) => ['error', 'critical'].includes(alertLevel(a))).length,
    }),
    [allAlerts],
  )
  // Last seven days, oldest → today (mirrors the Flutter spark bars).
  const [now] = useState(() => Date.now())
  const buckets = useMemo(() => {
    const counts = [0, 0, 0, 0, 0, 0, 0]
    for (const alert of allAlerts) {
      const raw = String(alert.created_at ?? '').replace('Z', '+00:00')
      const parsed = Date.parse(raw)
      if (Number.isNaN(parsed)) continue
      const delta = Math.floor((now - parsed) / 86_400_000)
      if (delta >= 0 && delta <= 6) counts[6 - delta] += 1
    }
    return counts
  }, [allAlerts, now])

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: qk.supervisors })
    await queryClient.invalidateQueries({ queryKey: qk.alerts() })
  }

  const remove = async (supervisor: Supervisor) => {
    await api.deleteSupervisor(supervisor.id)
    await refresh()
  }

  const ask = async (supervisor: Supervisor, question: string) => {
    if (!supervisor.session_id) return
    await api.askSupervisor(String(supervisor.session_id ?? ''), question)
    setAskOpen(null)
    await refresh()
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-[var(--page-pad)] py-3">
        <div className="min-w-0">
          <h1 className="truncate text-[var(--font-size-2xl)] font-semibold tracking-[-0.01em] text-fg">
          {t('supervision.title')}
        </h1>
        <p className="mt-0.5 text-[var(--font-size-sm)] text-fg-muted">
          {t('supervision.subtitle', {
            supervisors: rows.length,
            alerts: allAlerts.length,
          })}
        </p>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 gap-3 p-[var(--page-pad)] pt-0">
        <section className="flex w-2/5 shrink-0 flex-col gap-1.5 overflow-y-auto">
          <Button size="sm" onClick={() => { setEditing(null); setDialogOpen(true) }}>
            <Plus /> {t('supervision.add')}
          </Button>
          {rows.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs text-fg-subtle">
              {t('supervision.empty')}
            </p>
          ) : (
            rows.map((supervisor) => (
              <button
                key={supervisor.id}
                type="button"
                onClick={() => setSelectedId(supervisor.id)}
                className={cn(
                  'flex items-center gap-2 rounded-lg border px-3 py-2 text-left transition-colors',
                  supervisor.id === selectedId
                    ? 'border-[var(--accent-border)] bg-accent-dim'
                    : 'border-border bg-surface-1 hover:border-border-strong',
                )}
              >
                <div className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium text-fg">
                    {String(supervisor.name ?? supervisor.id)}
                  </span>
                  <span className="block truncate text-[10px] text-fg-subtle">
                    {String(supervisor.mode ?? 'remind')} · {sessionName(String(supervisor.session_id ?? ''))}
                  </span>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => { setEditing(supervisor); setDialogOpen(true) }}
                >
                  {t('supervision.edit')}
                </Button>
                <Button
                  size="sm"
                  variant="danger-ghost"
                  aria-label={t('supervision.delete')}
                  onClick={() => setConfirmDelete(supervisor)}
                >
                  <Trash2 size={13} />
                </Button>
              </button>
            ))
          )}
        </section>

        <section className="panel flex min-w-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
          {selected ? (
            <>
              <div>
                <h2 className="text-sm font-semibold text-fg">
                  {String(selected.name ?? selected.id)}
                </h2>
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                  <Badge variant="accent">{String(selected.mode ?? 'remind')}</Badge>
                  <Badge variant="neutral">
                    {t('supervision.targets', {
                      count: (selected.target_session_ids ?? []).length,
                    })}
                  </Badge>
                </div>
              </div>

              <div>
                <h3 className="text-xs font-semibold text-fg-muted">{t('supervision.digestTitle')}</h3>
                {digest.isLoading ? (
                  <p className="mt-1 text-[11px] text-fg-subtle">{t('supervision.loading')}</p>
                ) : (
                  <p className="mt-1 whitespace-pre-wrap text-[11px] leading-relaxed text-fg">
                    {digest.data?.digest || t('supervision.digestEmpty')}
                  </p>
                )}
              </div>

              <div>
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold text-fg-muted">
                    {t('supervision.ownAlerts', { count: ownAlerts.data?.length ?? 0 })}
                  </h3>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setAskOpen(selected)}
                    disabled={!selected.session_id}
                  >
                    <MessageSquare size={13} /> {t('supervision.ask')}
                  </Button>
                </div>
                {ownAlerts.isLoading ? (
                  <p className="mt-1 text-[11px] text-fg-subtle">{t('supervision.loading')}</p>
                ) : (ownAlerts.data ?? []).length === 0 ? (
                  <p className="mt-1 text-[11px] text-fg-subtle">{t('supervision.noAlerts')}</p>
                ) : (
                  <div className="mt-1 flex flex-col gap-1">
                    {(ownAlerts.data ?? []).map((alert) => (
                      <p key={String(alert.id ?? alert.created_at)} className="rounded-md border border-border bg-surface-2 px-2 py-1 text-[10px] text-fg-subtle">
                        {String(alert.severity ?? alert.level ?? 'info')} ·{' '}
                        {String(alert.message ?? alert.created_at ?? '')}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : (
            <p className="text-xs text-fg-subtle">{t('supervision.select')}</p>
          )}

          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold text-fg-muted">{t('supervision.globalAlerts')}</h3>
              <Select value={levelFilter} onValueChange={(value) => setLevelFilter((value ?? 'all') as typeof levelFilter)}>
                <SelectTrigger className="w-[132px]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">{t('supervision.filterAll')} ({levelCounts.all})</SelectItem>
                  <SelectItem value="warn">{t('supervision.filterWarn')} ({levelCounts.warn})</SelectItem>
                  <SelectItem value="error">{t('supervision.filterError')} ({levelCounts.error})</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="mt-1.5 flex items-end gap-1.5">
              {buckets.map((count, index) => (
                <div
                  key={index}
                  className="flex h-8 flex-1 items-end rounded-md bg-surface-2"
                  title={`${count}`}
                >
                  <div
                    className="w-full rounded-md bg-accent/70"
                    style={{ height: `${Math.max(8, (count / Math.max(1, ...buckets)) * 100)}%` }}
                  />
                </div>
              ))}
            </div>
            <div className="mt-1.5 flex flex-col gap-1">
              {visibleAlerts.length === 0 ? (
                <p className="text-[10px] text-fg-subtle">{t('supervision.noAlerts')}</p>
              ) : (
                visibleAlerts.slice(0, 20).map((alert) => (
                  <p
                    key={String(alert.id ?? alert.created_at)}
                    className="truncate text-[10px] text-fg-subtle"
                  >
                    {String(alert.created_at ?? '')} · {String(alert.supervisor_name ?? alert.supervisor_id ?? '')}{' '}
                    {String(alert.message ?? '')}
                  </p>
                ))
              )}
            </div>
          </div>
        </section>
      </div>

      <SupervisorDialog
        open={dialogOpen}
        supervisor={editing}
        modelOptions={modelOptions}
        sessionOptions={sessions.data ?? []}
        onOpenChange={(open) => {
          setDialogOpen(open)
          if (!open) setEditing(null)
        }}
        onSaved={async () => {
          setDialogOpen(false)
          setEditing(null)
          await refresh()
        }}
      />

      <ConfirmDialog
        open={confirmDelete !== null}
        title={t('supervision.confirmDeleteTitle')}
        description={t('supervision.confirmDeleteDesc', {
          name: String(confirmDelete?.name ?? confirmDelete?.id ?? ''),
        })}
        confirmLabel={t('supervision.delete')}
        onConfirm={async () => {
          if (confirmDelete) await remove(confirmDelete)
          setConfirmDelete(null)
        }}
        onOpenChange={(open) => {
          if (!open) setConfirmDelete(null)
        }}
      />

      <AskDialog
        supervisor={askOpen}
        onClose={() => setAskOpen(null)}
        onConfirm={(question) => {
          if (askOpen) void ask(askOpen, question)
        }}
      />
    </div>
  )
}

function SupervisorDialog({
  open,
  supervisor,
  modelOptions,
  sessionOptions,
  onOpenChange,
  onSaved,
}: {
  open: boolean
  supervisor: Supervisor | null
  modelOptions: Array<{ id: string; display_name: string }>
  sessionOptions: Array<{ id: string; name: string }>
  onOpenChange: (open: boolean) => void
  onSaved: () => void | Promise<void>
}) {
  const t = useT()
  const isEdit = supervisor !== null
  const [name, setName] = useState('')
  const [modelConfigId, setModelConfigId] = useState('')
  const [mode, setMode] = useState('remind')
  const [autoPause, setAutoPause] = useState(false)
  const [targets, setTargets] = useState<Set<string>>(new Set())
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!modelConfigId) {
      setError(t('supervision.required'))
      return
    }
    setBusy(true)
    setError(null)
    try {
      const values = {
        name: name.trim() || undefined,
        model_config_id: modelConfigId,
        mode,
        auto_pause: autoPause,
        target_session_ids: [...targets],
      }
      if (isEdit && supervisor) await api.updateSupervisor(supervisor.id, { values })
      else await api.createSupervisor({ values })
      onSaved()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(560px,calc(100vw-32px))]">
        <DialogHeader>
          <DialogTitle>
            {isEdit ? t('supervision.editTitle') : t('supervision.addTitle')}
          </DialogTitle>
          <DialogDescription>{t('supervision.dialogDesc')}</DialogDescription>
        </DialogHeader>
        {error ? (
          <p className="mx-5 mt-2 rounded-md border border-danger/40 bg-danger-dim px-2.5 py-1.5 text-xs text-danger">
            {error}
          </p>
        ) : null}
        <DialogBody className="grid gap-3">
          <Field label={t('supervision.name')}>
            <Input
              placeholder={t('supervision.name')}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t('supervision.model')}>
              <Select value={modelConfigId} onValueChange={setModelConfigId}>
                <SelectTrigger>
                  <SelectValue placeholder={t('supervision.modelPlaceholder')} />
                </SelectTrigger>
                <SelectContent>
                  {modelOptions.map((model) => (
                    <SelectItem key={model.id} value={model.id}>
                      {model.display_name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label={t('supervision.mode')}>
              <Select value={mode} onValueChange={(value) => setMode(value ?? 'remind')}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="remind">{t('supervision.modeRemind')}</SelectItem>
                  <SelectItem value="auto">{t('supervision.modeAuto')}</SelectItem>
                </SelectContent>
              </Select>
            </Field>
          </div>
          <label className="flex items-center gap-2 text-[11px] text-fg-muted">
            <Checkbox checked={autoPause} onCheckedChange={(checked) => setAutoPause(checked === true)} />
            {t('supervision.autoPause')}
          </label>
          <Field label={t('supervision.targetsLabel')} hint={t('supervision.targetsHint')}>
          <div className="flex flex-col gap-1">
            {sessionOptions.length === 0 ? (
              <p className="text-[11px] text-fg-subtle">{t('supervision.noSessions')}</p>
            ) : (
              sessionOptions.map((session) => (
                <label key={session.id} className="flex items-center gap-2 text-[11px] text-fg">
                  <Checkbox
                    checked={targets.has(session.id)}
                    onCheckedChange={(checked) => {
                      setTargets((current) => {
                        const next = new Set(current)
                        if (checked === true) next.add(session.id)
                        else next.delete(session.id)
                        return next
                      })
                    }}
                  />
                  <span className="truncate">{session.name}</span>
                </label>
              ))
            )}
          </div>
          </Field>
        </DialogBody>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
            {t('settings.dialog.cancel')}
          </Button>
          <Button onClick={submit} disabled={busy}>
            {busy ? t('settings.dialog.saving') : t('settings.dialog.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function AskDialog({
  supervisor,
  onClose,
  onConfirm,
}: {
  supervisor: Supervisor | null
  onClose: () => void
  onConfirm: (question: string) => void
}) {
  const t = useT()
  const [question, setQuestion] = useState('')
  if (!supervisor) return null
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className="w-[min(460px,calc(100vw-32px))]">
        <DialogHeader>
          <DialogTitle>{t('supervision.askTitle')}</DialogTitle>
          <DialogDescription>{t('supervision.askDesc', { name: String(supervisor.name ?? supervisor.id) })}</DialogDescription>
        </DialogHeader>
        <DialogBody>
          <Textarea
            rows={4}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={t('supervision.askPlaceholder')}
          />
        </DialogBody>
        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>
            {t('settings.dialog.cancel')}
          </Button>
          <Button onClick={() => onConfirm(question.trim())} disabled={!question.trim()}>
            {t('supervision.askSend')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
