import { ShieldCheck, ShieldOff } from 'lucide-react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { qk, useSessionPermissions } from '../../api/queries'
import { useT } from '../../lib/i18n'
import { formatDateTime } from '../../lib/utils'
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
import { SectionTitle } from '../../components/ui/page'
import { Skeleton } from '../../components/ui/spinner'
import { Switch } from '../../components/ui/switch'
import {
  PERMISSION_KEYS,
  WORKSPACE_SCOPED_PERMISSIONS,
  type PermissionGrant,
  type PermissionKey,
  permissionHintKey,
  permissionLabelKey,
} from './permission-meta'

export function PermissionsDialog({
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
  const permissionsQuery = useSessionPermissions(sessionId)
  const session = useAppStore((state) =>
    state.sessions.find((item) => item.id === sessionId),
  )
  const pushToast = useAppStore((state) => state.pushToast)
  const [busyKey, setBusyKey] = useState<string | null>(null)

  const permissions = permissionsQuery.data?.permissions ?? session?.permissions ?? {}
  const grants = (permissionsQuery.data?.grants ?? []) as unknown as PermissionGrant[]
  const hasWorkspace = Boolean(session?.workspace_path)

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.permissions(sessionId) }),
      queryClient.invalidateQueries({ queryKey: qk.session(sessionId) }),
      queryClient.invalidateQueries({ queryKey: qk.context(sessionId) }),
      queryClient.invalidateQueries({ queryKey: ['sessions'] }),
    ])
  }

  const toggle = async (key: PermissionKey, next: boolean) => {
    setBusyKey(key)
    try {
      if (next) await api.grantPermission(sessionId, key)
      else await api.revokePermission(sessionId, key)
      await refresh()
      pushToast({
        kind: 'success',
        title: next
          ? t('permission.toast.granted', { permission: t(permissionLabelKey(key)) })
          : t('permission.toast.revoked', { permission: t(permissionLabelKey(key)) }),
      })
    } catch (error) {
      pushToast({
        kind: 'error',
        title: t('toast.failed'),
        detail: error instanceof Error ? error.message : String(error),
      })
    } finally {
      setBusyKey(null)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(640px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShieldCheck size={17} className="text-accent" />
            {t('permission.title')}
          </DialogTitle>
          <DialogDescription>{t('permission.description')}</DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-4">
          {!hasWorkspace ? (
            <div className="rounded-lg border border-warning/35 bg-warning-dim px-3 py-2 text-[var(--font-size-sm)] text-fg-muted">
              {t('permission.workspaceHint')}
            </div>
          ) : null}

          {permissionsQuery.isLoading ? (
            <Skeleton className="h-40" />
          ) : (
            <section className="flex flex-col gap-2">
              <SectionTitle hint={t('permission.activeHint')}>
                {t('permission.matrix')}
              </SectionTitle>
              <div className="flex flex-col divide-y divide-border rounded-lg border border-border bg-surface-2">
                {PERMISSION_KEYS.map((key) => {
                  const checked = permissions[key] === true
                  const scoped = WORKSPACE_SCOPED_PERMISSIONS.includes(key)
                  const blocked = scoped && !checked && !hasWorkspace
                  return (
                    <div key={key} className="flex items-center gap-3 px-3 py-2.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[var(--font-size-sm)] font-medium text-fg">
                            {t(permissionLabelKey(key))}
                          </span>
                          <code className="font-mono text-[10px] text-fg-subtle">{key}</code>
                          {scoped ? (
                            <Badge variant="outline">{t('permission.needsWorkspace')}</Badge>
                          ) : null}
                        </div>
                        <div className="mt-0.5 text-[11px] text-fg-subtle">
                          {t(permissionHintKey(key))}
                        </div>
                      </div>
                      <Switch
                        checked={checked}
                        disabled={busyKey === key || blocked}
                        onCheckedChange={(value) => void toggle(key, value)}
                        aria-label={t(permissionLabelKey(key))}
                      />
                    </div>
                  )
                })}
              </div>
            </section>
          )}

          <section className="flex flex-col gap-2">
            <SectionTitle hint={`${grants.length}`}>{t('permission.grants')}</SectionTitle>
            {grants.length === 0 ? (
              <EmptyState compact icon={<ShieldOff />} title={t('permission.noGrants')} />
            ) : (
              <div className="overflow-hidden rounded-lg border border-border bg-surface-2">
                <div className="grid grid-cols-[1fr_auto_auto] gap-2 border-b border-border px-3 py-1.5 text-[10px] uppercase tracking-[0.12em] text-fg-subtle">
                  <span>{t('permission.permission')}</span>
                  <span>{t('permission.grantedBy')}</span>
                  <span>{t('permission.grantedAt')}</span>
                </div>
                <div className="max-h-[220px] overflow-y-auto">
                  {grants.map((grant) => {
                    const revoked = Boolean(grant.revoked_at)
                    return (
                      <div
                        key={grant.id}
                        className={`grid grid-cols-[1fr_auto_auto] items-center gap-2 border-b border-border/60 px-3 py-1.5 text-[11px] last:border-0 ${
                          revoked ? 'text-fg-subtle' : 'text-fg-muted'
                        }`}
                      >
                        <span className="flex min-w-0 items-center gap-1.5">
                          <span className="truncate">{grant.permission}</span>
                          {revoked ? (
                            <Badge variant="outline">{t('permission.revoked')}</Badge>
                          ) : (
                            <Badge variant="success">{t('permission.effective')}</Badge>
                          )}
                        </span>
                        <span className="truncate">{grant.granted_by ?? '—'}</span>
                        <span className="tabular-nums text-fg-subtle">
                          {formatDateTime(grant.granted_at)}
                        </span>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </section>
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={() => void refresh()}>
            {t('common.refresh')}
          </Button>
          <Button onClick={() => onOpenChange(false)}>{t('common.close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
