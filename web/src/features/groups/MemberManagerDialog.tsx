import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Trash2, UserPlus } from 'lucide-react'
import { api } from '../../api/endpoints'
import { qk } from '../../api/queries'
import type { Group } from '../../api/types'
import { useT } from '../../lib/i18n'
import { shortId } from '../../lib/utils'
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
import { orderedMembers } from './group-utils'

export function MemberManagerDialog({
  group,
  onOpenChange,
}: {
  group: Group
  onOpenChange: (open: boolean) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const sessions = useAppStore((state) => state.sessions)
  const pushToast = useAppStore((state) => state.pushToast)
  const [busy, setBusy] = useState(false)
  const [addSessionId, setAddSessionId] = useState('')
  const [addRole, setAddRole] = useState<'speaker' | 'user'>('speaker')
  const [error, setError] = useState<string | null>(null)

  const members = orderedMembers(group)
  const memberIds = new Set(members.map((member) => member.session_id))
  const candidates = sessions.filter(
    (session) => !session.archived && !memberIds.has(session.id),
  )

  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.groups }),
      queryClient.invalidateQueries({ queryKey: qk.group(group.id) }),
      queryClient.invalidateQueries({ queryKey: qk.groupProgress(group.id) }),
    ])
  }

  const run = async (action: () => Promise<unknown>, successTitle?: string) => {
    setBusy(true)
    setError(null)
    try {
      await action()
      await invalidate()
      if (successTitle) pushToast({ kind: 'success', title: successTitle })
      return true
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      setError(message)
      pushToast({ kind: 'error', title: t('group.error.control'), detail: message })
      return false
    } finally {
      setBusy(false)
    }
  }

  const move = (index: number, direction: -1 | 1) => {
    const target = index + direction
    if (target < 0 || target >= members.length) return
    const ordered = members.map((member) => member.session_id)
    const [moved] = ordered.splice(index, 1)
    ordered.splice(target, 0, moved)
    void run(
      () => api.reorderGroup(group.id, ordered),
      t('group.toast.membersUpdated'),
    )
  }

  const remove = (sessionId: string) => {
    void run(() => api.removeGroupMember(group.id, sessionId), t('group.toast.membersUpdated'))
  }

  const add = async () => {
    if (!addSessionId) return
    const ok = await run(
      () => api.addGroupMember(group.id, addSessionId, addRole),
      t('group.toast.membersUpdated'),
    )
    if (ok) setAddSessionId('')
  }

  return (
    <Dialog open onOpenChange={(next) => !busy && onOpenChange(next)}>
      <DialogContent className="w-[min(620px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle>{t('group.members.title')}</DialogTitle>
          <DialogDescription>{t('group.members.hint')}</DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-4">
          <div className="overflow-hidden rounded-lg border border-border">
            {members.map((member, index) => (
              <div
                key={member.session_id}
                className="flex items-center gap-2 border-b border-border/60 px-3 py-2 last:border-0"
              >
                <span className="w-5 shrink-0 font-mono text-[10px] tabular-nums text-fg-subtle">
                  {index + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-[var(--font-size-sm)] text-fg">
                      {member.name ?? member.session_id}
                    </span>
                    <Badge variant={member.role === 'user' ? 'accent' : 'outline'}>
                      {member.role === 'user'
                        ? t('group.members.roleUser')
                        : t('group.members.roleSpeaker')}
                    </Badge>
                    {member.status === 'deleted' ? (
                      <Badge variant="danger">{t('group.members.deleted')}</Badge>
                    ) : null}
                  </span>
                  <span className="block font-mono text-[10px] text-fg-subtle">
                    {shortId(member.session_id, 16)}
                    {member.model_display_name ? ` · ${member.model_display_name}` : ''}
                  </span>
                </span>
                <div className="flex shrink-0 items-center gap-0.5">
                  <Button
                    size="icon-xs"
                    variant="ghost"
                    aria-label={t('group.members.up')}
                    disabled={busy || index === 0}
                    onClick={() => move(index, -1)}
                  >
                    <ArrowUp />
                  </Button>
                  <Button
                    size="icon-xs"
                    variant="ghost"
                    aria-label={t('group.members.down')}
                    disabled={busy || index === members.length - 1}
                    onClick={() => move(index, 1)}
                  >
                    <ArrowDown />
                  </Button>
                  <Button
                    size="icon-xs"
                    variant="danger-ghost"
                    aria-label={t('group.members.remove')}
                    disabled={busy || member.status === 'deleted'}
                    onClick={() => remove(member.session_id)}
                  >
                    <Trash2 />
                  </Button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-col gap-2 rounded-lg border border-border bg-surface-2/50 p-3">
            <div className="flex items-center gap-2 text-[11px] font-medium text-fg-muted">
              <UserPlus size={13} /> {t('group.members.add')}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={addSessionId}
                onChange={(event) => setAddSessionId(event.target.value)}
                aria-label={t('group.members.pick')}
                className="h-8 min-w-0 flex-1 rounded-lg border border-border bg-surface-2 px-2 text-[var(--font-size-sm)] text-fg focus:border-[var(--border-focus)] focus:outline-none"
              >
                <option value="">{t('group.members.pick')}</option>
                {candidates.map((session) => (
                  <option key={session.id} value={session.id}>
                    {session.name} · {session.adapter_type}
                  </option>
                ))}
              </select>
              <select
                value={addRole}
                onChange={(event) => setAddRole(event.target.value === 'user' ? 'user' : 'speaker')}
                aria-label={t('group.members.title')}
                className="h-8 rounded-lg border border-border bg-surface-2 px-2 text-[var(--font-size-sm)] text-fg focus:border-[var(--border-focus)] focus:outline-none"
              >
                <option value="speaker">{t('group.members.roleSpeaker')}</option>
                <option value="user">{t('group.members.roleUser')}</option>
              </select>
              <Button size="sm" variant="secondary" disabled={busy || !addSessionId} onClick={() => void add()}>
                {t('group.members.add')}
              </Button>
            </div>
            {candidates.length === 0 ? (
              <span className="text-[10px] text-fg-subtle">{t('group.members.none')}</span>
            ) : (
              <span className="text-[10px] text-fg-subtle">{t('group.members.addHint')}</span>
            )}
          </div>

          {error ? (
            <div className="rounded-md border border-danger/40 bg-danger-dim px-3 py-2 text-[var(--font-size-sm)] text-danger">
              {error}
            </div>
          ) : null}
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>
            {t('common.close')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
