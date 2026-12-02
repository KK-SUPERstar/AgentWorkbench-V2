import { Archive, Plus, Search, Settings2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAppStore, type SessionFilter } from '../../stores/app'
import { useSessions } from '../../api/queries'
import type { Session } from '../../api/types'
import { isRunningStatus, needsAttention, cn } from '../../lib/utils'
import { useT } from '../../lib/i18n'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import { ResizeHandle } from '../../components/ui/resize-handle'
import { Tooltip } from '../../components/ui/tooltip'
import { SessionRow } from './SessionRow'
import { NavItems } from './NavItems'

export function Sidebar() {
  const t = useT()
  const navigate = useNavigate()
  const [showArchived, setShowArchived] = useState(false)
  const sessionsQuery = useSessions(false)
  const archivedQuery = useSessions(true)
  const storeSessions = useAppStore((state) => state.sessions)
  const search = useAppStore((state) => state.search)
  const filter = useAppStore((state) => state.filter)
  const setSearch = useAppStore((state) => state.setSearch)
  const setFilter = useAppStore((state) => state.setFilter)
  const openDialog = useAppStore((state) => state.openDialog)
  const unread = useAppStore((state) => state.unread)
  const selectedSessionId = useAppStore((state) => state.selectedSessionId)
  const width = useAppStore((state) => state.prefs.sidebarWidth)
  const setPref = useAppStore((state) => state.setPref)

  const sessions = useMemo(
    () => (storeSessions.length ? storeSessions : (sessionsQuery.data ?? [])),
    [storeSessions, sessionsQuery.data],
  )
  const archived = useMemo(
    () => (showArchived ? (archivedQuery.data ?? []).filter((s) => s.archived) : []),
    [archivedQuery.data, showArchived],
  )

  const filtered = useMemo(() => sessions.filter((session) => matches(session, filter, unread)), [
    sessions,
    filter,
    unread,
  ])
  const visible = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return filtered
    return filtered.filter((session) => {
      const haystack = `${session.name} ${session.model_snapshot?.display_name ?? ''} ${
        session.workspace_path ?? ''
      }`.toLowerCase()
      return haystack.includes(term)
    })
  }, [filtered, search])

  const openSession = (session: Session) => {
    useAppStore.getState().selectSession(session.id)
    navigate(`/workbench/${session.id}`)
  }

  return (
    <aside
      className="relative flex h-full shrink-0 flex-col border-r border-border bg-surface-1"
      style={{ width }}
      aria-label="Sessions"
    >
      <div className="flex h-[52px] shrink-0 items-center gap-2.5 px-3">
        <div className="flex size-7 items-center justify-center rounded-md bg-accent text-[13px] font-bold text-accent-ink">
          AW
        </div>
        <div className="min-w-0 flex-1 leading-tight">
          <div className="truncate text-[var(--font-size-sm)] font-semibold tracking-[-0.01em] text-fg">
            {t('app.name')}
          </div>
          <div className="truncate text-[10px] uppercase tracking-[0.14em] text-fg-subtle">
            {t('app.tagline')}
          </div>
        </div>
        <Tooltip content={t('session.new')}>
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label={t('session.new')}
            onClick={() => openDialog('new-session')}
          >
            <Plus />
          </Button>
        </Tooltip>
      </div>

      <NavItems />

      <div className="mt-1 flex min-h-0 flex-1 flex-col border-t border-border pt-2">
        <div className="flex items-center justify-between px-3">
          <div className="flex items-baseline gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.16em] text-fg-subtle">
              会话
            </span>
            <span className="text-[10px] tabular-nums text-fg-subtle">{sessions.length}</span>
          </div>
          <div className="flex items-center gap-0.5">
            <Tooltip content="显示归档">
              <Button
                size="icon-xs"
                variant={showArchived ? 'soft' : 'ghost'}
                onClick={() => setShowArchived((value) => !value)}
                aria-label="显示归档"
                aria-pressed={showArchived}
              >
                <Archive />
              </Button>
            </Tooltip>
            <Tooltip content={t('session.new')}>
              <Button
                size="icon-xs"
                variant="ghost"
                onClick={() => openDialog('new-session')}
                aria-label={t('session.new')}
              >
                <Plus />
              </Button>
            </Tooltip>
          </div>
        </div>

        <div className="px-3 pb-2 pt-2">
          <div className="relative">
            <Search
              size={13}
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-fg-subtle"
            />
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t('session.search')}
              className="h-8 pl-7 text-[var(--font-size-sm)]"
              aria-label={t('session.search')}
            />
          </div>
          <div className="mt-2 flex items-center gap-1">
            {(
              [
                ['all', t('session.filter.all')],
                ['running', t('session.filter.running')],
                ['attention', t('session.filter.attention')],
              ] as [SessionFilter, string][]
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => setFilter(value)}
                className={cn(
                  'rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors',
                  filter === value
                    ? 'bg-surface-3 text-fg'
                    : 'text-fg-subtle hover:bg-surface-2 hover:text-fg-muted',
                )}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
          {sessionsQuery.isLoading && !storeSessions.length ? (
            <div className="space-y-1.5 px-1 py-2">
              {[0, 1, 2].map((index) => (
                <div key={index} className="shimmer h-11 rounded-lg" />
              ))}
            </div>
          ) : visible.length === 0 ? (
            <div className="px-3 py-8 text-center text-[var(--font-size-xs)] leading-relaxed text-fg-subtle">
              {sessions.length === 0 ? t('session.emptyHint') : t('session.noMatch')}
            </div>
          ) : (
            <div className="flex flex-col gap-0.5">
              {visible.map((session) => (
                <SessionRow
                  key={session.id}
                  session={session}
                  active={session.id === selectedSessionId}
                  unreadCount={unread[session.id] ?? 0}
                  onOpen={openSession}
                />
              ))}
            </div>
          )}

          {showArchived ? (
            <div className="mt-3 border-t border-border pt-2">
              <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-[0.16em] text-fg-subtle">
                {t('session.archived')}
              </div>
              {archived.length === 0 ? (
                <div className="px-2 py-2 text-[11px] text-fg-subtle">{t('common.none')}</div>
              ) : (
                archived.map((session) => (
                  <SessionRow
                    key={session.id}
                    session={session}
                    active={session.id === selectedSessionId}
                    unreadCount={0}
                    onOpen={openSession}
                  />
                ))
              )}
            </div>
          ) : null}
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-border px-3 py-2">
        <div className="flex min-w-0 items-center gap-2 text-[11px] text-fg-subtle">
          <Settings2 size={12} />
          <span className="truncate">127.0.0.1 · {t('app.tagline')}</span>
        </div>
        <ConnectionDot />
      </div>

      <ResizeHandle
        edge="right"
        label={t('layout.resizeSidebar')}
        value={width}
        min={240}
        max={380}
        onChange={(next) => setPref('sidebarWidth', next)}
      />
    </aside>
  )
}

function ConnectionDot() {
  const t = useT()
  const connection = useAppStore((state) => state.connection)
  const backendStatus = useAppStore((state) => state.backendStatus)
  const offline = backendStatus === 'offline'
  const tone =
    offline
      ? 'bg-danger'
      : connection === 'connected'
        ? 'bg-success'
        : connection === 'connecting' || connection === 'reconnecting'
          ? 'bg-warning'
          : 'bg-danger'
  const label =
    offline
      ? t('connection.backendOffline')
      : connection === 'connected'
        ? t('connection.connected')
        : connection === 'reconnecting'
          ? t('connection.reconnecting')
          : connection === 'connecting'
            ? t('connection.connecting')
            : t('connection.disconnected')
  return (
    <Tooltip content={label}>
      <span className="flex items-center gap-1.5 text-[10px] text-fg-subtle">
        <span className={cn('size-1.5 rounded-full', tone, connection === 'connected' && 'pulse-live')} />
        {label}
      </span>
    </Tooltip>
  )
}

function matches(
  session: Session,
  filter: SessionFilter,
  unread: Record<string, number>,
): boolean {
  if (filter === 'all') return true
  if (filter === 'running') return isRunningStatus(session.status)
  return needsAttention(session.status) || (unread[session.id] ?? 0) > 0 || !session.workspace_path
}
