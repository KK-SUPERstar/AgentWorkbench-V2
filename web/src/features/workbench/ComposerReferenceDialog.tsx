import { ArrowUp, Folder, Link2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { useT } from '../../lib/i18n'
import { cn, shortId } from '../../lib/utils'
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
import { EmptyState } from '../../components/ui/empty-state'
import { Input } from '../../components/ui/input'
import { Spinner } from '../../components/ui/spinner'
import type { ComposerReference } from './composer-refs'
import { referenceId } from './composer-refs'

export type ReferenceDialogMode = 'workspace' | 'session' | 'url'

export function ComposerReferenceDialog({
  mode,
  open,
  workspacePath,
  onOpenChange,
  onCreate,
}: {
  mode: ReferenceDialogMode
  open: boolean
  workspacePath?: string | null
  onOpenChange: (open: boolean) => void
  onCreate: (reference: ComposerReference) => void
}) {
  const t = useT()
  const sessions = useAppStore((state) => state.sessions)
  const [path, setPath] = useState(workspacePath ?? '')
  const [search, setSearch] = useState('')
  const [url, setUrl] = useState('')
  const [urlError, setUrlError] = useState('')

  const listing = useQuery({
    queryKey: ['fs-dirs', path],
    queryFn: () => api.fsList(path || undefined),
    enabled: open && mode === 'workspace' && Boolean(path),
    staleTime: 10_000,
  })

  const filteredSessions = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return sessions
      .filter((session) => !session.archived)
      .filter(
        (session) =>
          !needle ||
          session.name.toLowerCase().includes(needle) ||
          session.id.toLowerCase().includes(needle),
      )
      .slice(0, 40)
  }, [sessions, search])

  const title =
    mode === 'workspace'
      ? t('composer.workspaceRef.title')
      : mode === 'session'
        ? t('composer.sessionRef.title')
        : t('composer.urlRef.title')

  const submit = () => {
    if (mode === 'workspace') {
      const value = path.trim()
      if (!value) return
      onCreate({
        id: referenceId('workspace', value),
        kind: 'workspace',
        label: value.split(/[\\/]/).filter(Boolean).pop() ?? value,
        value,
        detail: t('composer.workspaceRef.detail'),
      })
      onOpenChange(false)
      return
    }
    if (mode === 'url') {
      const value = url.trim()
      try {
        const parsed = new URL(value)
        if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('protocol')
      } catch {
        setUrlError(t('composer.urlRef.invalid'))
        return
      }
      onCreate({
        id: referenceId('url', value),
        kind: 'url',
        label: value,
        value,
        detail: t('composer.urlRef.detail'),
      })
      onOpenChange(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(600px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {mode === 'workspace'
              ? t('composer.workspaceRef.hint')
              : mode === 'session'
                ? t('composer.sessionRef.hint')
                : t('composer.urlRef.hint')}
          </DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          {mode === 'workspace' ? (
            <>
              <div className="flex items-center gap-2">
                <Input
                  value={path}
                  onChange={(event) => setPath(event.target.value)}
                  placeholder={t('composer.workspaceRef.placeholder')}
                  aria-label={t('composer.workspaceRef.title')}
                />
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!listing.data?.parent}
                  onClick={() => setPath(listing.data?.parent ?? path)}
                >
                  <ArrowUp /> {t('composer.workspaceRef.up')}
                </Button>
              </div>
              {!path ? (
                <EmptyState compact title={t('composer.workspaceRef.empty')} />
              ) : listing.isLoading ? (
                <div className="flex justify-center py-6">
                  <Spinner />
                </div>
              ) : listing.error ? (
                <div className="rounded-lg border border-danger/35 bg-danger-dim px-3 py-2 text-[11px] text-fg-muted">
                  {listing.error instanceof Error ? listing.error.message : String(listing.error)}
                </div>
              ) : (listing.data?.entries ?? []).length === 0 ? (
                <EmptyState compact title={t('composer.workspaceRef.noDirs')} />
              ) : (
                <div className="max-h-64 overflow-y-auto rounded-lg border border-border">
                  {(listing.data?.entries ?? []).map((entry) => (
                    <button
                      key={entry.path}
                      type="button"
                      onClick={() => setPath(entry.path)}
                      className={cn(
                        'flex w-full items-center gap-2 border-b border-border/60 px-3 py-1.5 text-left text-[var(--font-size-sm)] text-fg-muted last:border-0',
                        'hover:bg-surface-2 hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)]',
                      )}
                    >
                      <Folder size={13} className="shrink-0 text-fg-subtle" />
                      <span className="truncate">{entry.name}</span>
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : null}

          {mode === 'session' ? (
            <>
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder={t('composer.sessionRef.search')}
                aria-label={t('composer.sessionRef.search')}
              />
              {filteredSessions.length === 0 ? (
                <EmptyState compact title={t('composer.sessionRef.empty')} />
              ) : (
                <div className="max-h-72 overflow-y-auto rounded-lg border border-border">
                  {filteredSessions.map((session) => (
                    <button
                      key={session.id}
                      type="button"
                      onClick={() => {
                        onCreate({
                          id: referenceId('session', session.id),
                          kind: 'session',
                          label: session.name,
                          value: session.id,
                          detail: t('composer.sessionRef.detail'),
                        })
                        onOpenChange(false)
                      }}
                      className="flex w-full items-center justify-between gap-3 border-b border-border/60 px-3 py-2 text-left last:border-0 hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)]"
                    >
                      <span className="min-w-0">
                        <span className="block truncate text-[var(--font-size-sm)] text-fg">
                          {session.name}
                        </span>
                        <span className="block font-mono text-[10px] text-fg-subtle">
                          {shortId(session.id, 14)}
                        </span>
                      </span>
                      <span className="shrink-0 text-[10px] text-fg-subtle">
                        {session.model_snapshot?.display_name ?? session.adapter_type}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : null}

          {mode === 'url' ? (
            <>
              <div className="flex items-center gap-2">
                <Link2 size={14} className="shrink-0 text-fg-subtle" />
                <Input
                  value={url}
                  onChange={(event) => {
                    setUrl(event.target.value)
                    setUrlError('')
                  }}
                  placeholder="https://"
                  aria-label={t('composer.urlRef.title')}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      event.preventDefault()
                      submit()
                    }
                  }}
                />
              </div>
              {urlError ? <div className="text-[11px] text-danger">{urlError}</div> : null}
            </>
          ) : null}
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t('common.cancel')}
          </Button>
          {mode !== 'session' ? (
            <Button onClick={submit} disabled={mode === 'workspace' ? !path.trim() : !url.trim()}>
              {t('composer.refAdd')}
            </Button>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
