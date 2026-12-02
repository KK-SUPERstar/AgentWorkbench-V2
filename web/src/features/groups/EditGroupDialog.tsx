import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { qk } from '../../api/queries'
import type { Group } from '../../api/types'
import { useT } from '../../lib/i18n'
import { useAppStore } from '../../stores/app'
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
import { Input } from '../../components/ui/input'
import { Switch } from '../../components/ui/switch'

export function EditGroupDialog({
  group,
  running,
  onOpenChange,
}: {
  group: Group
  running: boolean
  onOpenChange: (open: boolean) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const [name, setName] = useState(group.name)
  const [objective, setObjective] = useState(group.objective ?? '')
  const [maxRounds, setMaxRounds] = useState(String(group.max_rounds ?? 0))
  const [autoRelay, setAutoRelay] = useState(Boolean(group.auto_relay))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    if (!name.trim()) {
      setError(t('group.dialog.name') + ' — ' + t('common.required'))
      return
    }
    setBusy(true)
    setError(null)
    try {
      await api.updateGroup(group.id, {
        name: name.trim(),
        objective: objective.trim(),
        max_rounds: Math.max(0, Number.parseInt(maxRounds, 10) || 0),
        auto_relay: autoRelay,
      })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.groups }),
        queryClient.invalidateQueries({ queryKey: qk.group(group.id) }),
        queryClient.invalidateQueries({ queryKey: qk.groupProgress(group.id) }),
      ])
      pushToast({ kind: 'success', title: t('toast.saved') })
      onOpenChange(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!busy) onOpenChange(next)
      }}
    >
      <DialogContent className="w-[min(560px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle>{t('group.dialog.edit.title')}</DialogTitle>
          <DialogDescription>{t('group.dialog.edit.desc')}</DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium text-fg-muted">{t('group.dialog.name')}</span>
            <Input value={name} onChange={(event) => setName(event.target.value)} disabled={running} />
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium text-fg-muted">{t('group.dialog.objective')}</span>
            <textarea
              value={objective}
              onChange={(event) => setObjective(event.target.value)}
              rows={3}
              className="min-h-[72px] w-full resize-y rounded-lg border border-border bg-surface-2 px-3 py-2 text-[var(--font-size-base)] text-fg placeholder:text-fg-subtle focus:border-[var(--border-focus)] focus:outline-none focus:ring-1 focus:ring-[var(--border-focus)]/40"
            />
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <span className="text-[11px] font-medium text-fg-muted">{t('group.dialog.maxRounds')}</span>
              <Input
                type="number"
                min={0}
                value={maxRounds}
                onChange={(event) => setMaxRounds(event.target.value)}
                disabled={running}
              />
            </label>
            <div className="flex flex-col gap-1.5">
              <span className="text-[11px] font-medium text-fg-muted">{t('group.dialog.autoRelay')}</span>
              <div className="flex h-[var(--control-h)] items-center gap-2 rounded-lg border border-border bg-surface-2 px-3">
                <Switch
                  checked={autoRelay}
                  onCheckedChange={setAutoRelay}
                  disabled={running}
                  aria-label={t('group.dialog.autoRelay')}
                />
                <span className="text-[11px] text-fg-subtle">{t('group.dialog.autoRelayHint')}</span>
              </div>
            </div>
          </div>
          {running ? (
            <div className="rounded-md border border-warning/35 bg-warning-dim px-3 py-2 text-[11px] text-fg-muted">
              {t('group.dialog.edit.desc')}
            </div>
          ) : null}
          {error ? (
            <div className="rounded-md border border-danger/40 bg-danger-dim px-3 py-2 text-[var(--font-size-sm)] text-danger">
              {error}
            </div>
          ) : null}
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void submit()} disabled={busy || !name.trim()}>
            {busy ? t('common.saving') : t('common.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
