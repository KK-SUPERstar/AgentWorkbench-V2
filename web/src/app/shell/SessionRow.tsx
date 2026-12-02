import { Archive, ArchiveRestore, Info, MoreHorizontal, Pencil, ShieldCheck, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import type { Session } from '../../api/types'
import { useT } from '../../lib/i18n'
import { cn, formatTime, isRunningStatus, needsAttention } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '../../components/ui/menu'

export function SessionRow({
  session,
  active,
  unreadCount,
  onOpen,
}: {
  session: Session
  active: boolean
  unreadCount: number
  onOpen: (session: Session) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const openDialog = useAppStore((state) => state.openDialog)
  const [renameOpen, setRenameOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [name, setName] = useState(session.name)
  const [purgeMemory, setPurgeMemory] = useState(false)
  const [busy, setBusy] = useState(false)
  const status = session.status || 'idle'
  const running = isRunningStatus(status)
  const attention = needsAttention(status) || Boolean(!session.workspace_path && !session.archived)
  const model = session.model_snapshot?.display_name || session.model_snapshot?.model_id || ''
  const workspace = session.workspace_path ? basename(session.workspace_path) : ''

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ['sessions'] })
  }

  const rename = async () => {
    const next = name.trim()
    if (!next || next === session.name) {
      setRenameOpen(false)
      return
    }
    setBusy(true)
    try {
      await api.updateSession(session.id, { name: next })
      await refresh()
      pushToast({ kind: 'success', title: t('toast.saved') })
      setRenameOpen(false)
    } catch (error) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${error}` })
    } finally {
      setBusy(false)
    }
  }

  const archive = async () => {
    try {
      if (session.archived) await api.unarchiveSession(session.id)
      else await api.archiveSession(session.id)
      await refresh()
      pushToast({ kind: 'success', title: session.archived ? t('session.unarchive') : t('session.archive') })
    } catch (error) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${error}` })
    }
  }

  const remove = async () => {
    setBusy(true)
    try {
      await api.deleteSession(session.id, purgeMemory ? 'purge_session_only' : 'keep')
      await refresh()
      useAppStore.getState().closeTab(session.id)
      pushToast({ kind: 'success', title: t('toast.deleted') })
      setDeleteOpen(false)
    } catch (error) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${error}` })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div
        role="button"
        tabIndex={0}
        onClick={() => onOpen(session)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault()
            onOpen(session)
          }
        }}
        className={cn(
          'group relative flex cursor-pointer flex-col gap-0.5 rounded-lg px-2.5 py-1.5 transition-colors',
          active ? 'bg-surface-3' : 'hover:bg-surface-2',
        )}
      >
        {active ? (
          <span className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-accent" />
        ) : null}
        <div className="flex items-center gap-1.5">
          <span
            className={cn(
              'size-1.5 shrink-0 rounded-full',
              running ? 'bg-accent pulse-live' : attention ? 'bg-warning' : 'bg-fg-subtle/60',
            )}
          />
          <span
            className={cn(
              'min-w-0 flex-1 truncate text-[var(--font-size-sm)]',
              active ? 'font-medium text-fg' : 'text-fg-muted group-hover:text-fg',
            )}
          >
            {session.name || t('common.unknown')}
          </span>
          {unreadCount > 0 ? (
            <span className="flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-[10px] font-semibold tabular-nums text-accent-ink">
              {unreadCount > 99 ? '99+' : unreadCount}
            </span>
          ) : null}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                onClick={(event) => event.stopPropagation()}
                className="flex size-5 shrink-0 items-center justify-center rounded text-fg-subtle opacity-0 transition-opacity hover:bg-surface-4 hover:text-fg focus-visible:opacity-100 group-hover:opacity-100"
                aria-label={t('common.more')}
              >
                <MoreHorizontal size={13} />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => openDialog('session-info', { sessionId: session.id })}>
                <Info /> {t('session.info')}
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => openDialog('permissions', { sessionId: session.id })}>
                <ShieldCheck /> {t('session.permissions')}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onSelect={() => {
                  setName(session.name)
                  setRenameOpen(true)
                }}
              >
                <Pencil /> {t('session.rename')}
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => void archive()}>
                {session.archived ? <ArchiveRestore /> : <Archive />}
                {session.archived ? t('session.unarchive') : t('session.archive')}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                destructive
                onSelect={() => {
                  setPurgeMemory(false)
                  setDeleteOpen(true)
                }}
              >
                <Trash2 /> {t('session.delete')}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
        <div className="flex items-center gap-1.5 pl-3 text-[10px] text-fg-subtle">
          <span className={cn(running && 'text-accent', attention && !running && 'text-warning')}>
            {t(`status.${status}`, {})}
          </span>
          {model ? (
            <>
              <span className="text-fg-subtle/50">·</span>
              <span className="truncate">{model}</span>
            </>
          ) : null}
          {workspace ? (
            <>
              <span className="text-fg-subtle/50">·</span>
              <span className="truncate">{workspace}</span>
            </>
          ) : null}
          <span className="ml-auto shrink-0 tabular-nums">{formatTime(session.updated_at)}</span>
        </div>
      </div>

      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogContent className="w-[min(420px,calc(100vw-40px))]">
          <DialogHeader>
            <DialogTitle>{t('session.rename')}</DialogTitle>
          </DialogHeader>
          <DialogBody>
            <Input
              value={name}
              autoFocus
              onChange={(event) => setName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') void rename()
              }}
            />
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRenameOpen(false)}>
              {t('common.cancel')}
            </Button>
            <Button onClick={() => void rename()} disabled={busy || !name.trim()}>
              {busy ? t('common.saving') : t('common.save')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent className="w-[min(460px,calc(100vw-40px))]">
          <DialogHeader>
            <DialogTitle>{t('dialog.deleteSession.title')}</DialogTitle>
            <DialogDescription>{t('dialog.deleteSession.body')}</DialogDescription>
          </DialogHeader>
          <DialogBody>
            <div className="rounded-lg border border-border bg-surface-2 px-3 py-2 text-[var(--font-size-sm)] text-fg">
              {session.name}
            </div>
            <label className="mt-3 flex items-center gap-2 text-[var(--font-size-sm)] text-fg-muted">
              <Checkbox
                checked={purgeMemory}
                onCheckedChange={(value) => setPurgeMemory(value === true)}
              />
              {t('dialog.deleteSession.memoryPurge')}
            </label>
          </DialogBody>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleteOpen(false)}>
              {t('common.cancel')}
            </Button>
            <Button variant="danger" onClick={() => void remove()} disabled={busy}>
              {t('common.delete')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

function basename(path: string): string {
  const parts = path.split(/[\\/]/).filter(Boolean)
  return parts[parts.length - 1] ?? path
}
