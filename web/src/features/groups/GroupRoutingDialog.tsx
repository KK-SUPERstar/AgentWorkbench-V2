import { ArrowLeftRight, ArrowRight, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { qk } from '../../api/queries'
import type { Group, GroupRoute } from '../../api/types'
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
import { Field, Textarea } from '../../components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../../components/ui/select'
import { useT } from '../../lib/i18n'
import { useAppStore } from '../../stores/app'
import { orderedMembers } from './group-utils'

type DraftRoute = GroupRoute & { key: string }

function routeKey(): string {
  return `route-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export function GroupRoutingDialog({
  group,
  open,
  onOpenChange,
}: {
  group: Group
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const members = orderedMembers(group).filter((member) => member.role !== 'user')
  const [routes, setRoutes] = useState<DraftRoute[]>(() =>
    (group.routes ?? []).map((route) => ({ ...route, key: route.id ?? routeKey() })),
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const nameOf = (sessionId: string) =>
    members.find((member) => member.session_id === sessionId)?.name ?? sessionId

  const addRoute = () => {
    const source = members.find(
      (member) => !routes.some((route) => route.source_session_id === member.session_id),
    )?.session_id
    const target = members.find((member) => member.session_id !== source)?.session_id
    if (!source || !target) {
      setError(t('group.routing.noAvailablePair'))
      return
    }
    setRoutes((current) => [
      ...current,
      {
        key: routeKey(),
        source_session_id: source,
        target_session_id: target,
        direction: 'one_way',
        header_text: '',
        footer_text: '',
      },
    ])
    setError(null)
  }

  const patchRoute = (key: string, patch: Partial<DraftRoute>) => {
    setRoutes((current) => current.map((route) => (route.key === key ? { ...route, ...patch } : route)))
  }

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      const seen = new Set<string>()
      for (const route of routes) {
        if (!route.source_session_id || !route.target_session_id) {
          throw new Error(t('group.routing.needEndpoints'))
        }
        if (route.source_session_id === route.target_session_id) {
          throw new Error(t('group.routing.sameMember'))
        }
        const occupied = route.direction === 'two_way'
          ? [route.source_session_id, route.target_session_id]
          : [route.source_session_id]
        if (occupied.some((sessionId) => seen.has(sessionId))) {
          throw new Error(t('group.routing.duplicateSource'))
        }
        occupied.forEach((sessionId) => seen.add(sessionId))
      }
      await api.updateGroup(group.id, {
        routes: routes.map((route) => ({
          source_session_id: route.source_session_id,
          target_session_id: route.target_session_id,
          direction: route.direction,
          header_text: route.header_text,
          footer_text: route.footer_text,
        })),
      })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.groups }),
        queryClient.invalidateQueries({ queryKey: qk.group(group.id) }),
        queryClient.invalidateQueries({ queryKey: qk.groupProgress(group.id) }),
      ])
      pushToast({ kind: 'success', title: t('group.routing.saved') })
      onOpenChange(false)
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      setError(message)
      pushToast({ kind: 'error', title: t('group.routing.saveFailed'), detail: message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(920px,calc(100vw-32px))] max-h-[min(88vh,820px)]">
        <DialogHeader>
          <DialogTitle>{t('group.routing.title')}</DialogTitle>
          <DialogDescription>{t('group.routing.description')}</DialogDescription>
        </DialogHeader>
        {error ? (
          <div className="mx-5 mt-2 rounded-md border border-danger/40 bg-danger-dim px-3 py-2 text-xs text-danger">
            {error}
          </div>
        ) : null}
        <DialogBody className="flex flex-col gap-3 overflow-y-auto">
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-fg-muted">{t('group.routing.hint')}</p>
            <Button size="sm" variant="secondary" onClick={addRoute} disabled={members.length < 2}>
              <Plus /> {t('group.routing.add')}
            </Button>
          </div>

          {routes.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border px-4 py-8 text-center text-xs text-fg-subtle">
              {t('group.routing.empty')}
            </div>
          ) : (
            routes.map((route, index) => (
              <section key={route.key} className="rounded-xl border border-border bg-surface-2 p-3">
                <div className="flex items-center gap-2">
                  <span className="flex size-6 items-center justify-center rounded-full bg-accent-dim text-[10px] font-semibold text-accent">
                    {index + 1}
                  </span>
                  <div className="grid min-w-0 flex-1 gap-2 md:grid-cols-[1fr_150px_1fr]">
                    <Select
                      value={route.source_session_id}
                      onValueChange={(value) => patchRoute(route.key, { source_session_id: value ?? '' })}
                    >
                      <SelectTrigger aria-label={t('group.routing.source')}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {members.map((member) => (
                          <SelectItem key={member.session_id} value={member.session_id}>
                            {member.name ?? member.session_id}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select
                      value={route.direction}
                      onValueChange={(value) => patchRoute(route.key, {
                        direction: (value ?? 'one_way') as GroupRoute['direction'],
                      })}
                    >
                      <SelectTrigger aria-label={t('group.routing.direction')}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="one_way">{t('group.routing.oneWay')}</SelectItem>
                        <SelectItem value="two_way">{t('group.routing.twoWay')}</SelectItem>
                      </SelectContent>
                    </Select>
                    <Select
                      value={route.target_session_id}
                      onValueChange={(value) => patchRoute(route.key, { target_session_id: value ?? '' })}
                    >
                      <SelectTrigger aria-label={t('group.routing.target')}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {members.map((member) => (
                          <SelectItem key={member.session_id} value={member.session_id}>
                            {member.name ?? member.session_id}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="hidden shrink-0 items-center gap-1 text-[10px] text-fg-subtle xl:flex">
                    {route.direction === 'two_way' ? <ArrowLeftRight size={14} /> : <ArrowRight size={14} />}
                    <span>{nameOf(route.source_session_id)}</span>
                  </div>
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label={t('group.routing.remove')}
                    onClick={() => setRoutes((current) => current.filter((item) => item.key !== route.key))}
                  >
                    <Trash2 />
                  </Button>
                </div>
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  <Field label={t('group.routing.header')} hint={t('group.routing.headerHint')}>
                    <Textarea
                      rows={3}
                      maxLength={2000}
                      value={route.header_text}
                      onChange={(event) => patchRoute(route.key, { header_text: event.target.value })}
                    />
                  </Field>
                  <Field label={t('group.routing.footer')} hint={t('group.routing.footerHint')}>
                    <Textarea
                      rows={3}
                      maxLength={2000}
                      value={route.footer_text}
                      onChange={(event) => patchRoute(route.key, { footer_text: event.target.value })}
                    />
                  </Field>
                </div>
              </section>
            ))
          )}
        </DialogBody>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save()} disabled={busy}>
            {busy ? t('common.saving') : t('group.routing.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
