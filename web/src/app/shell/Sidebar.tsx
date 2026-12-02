import { ChevronDown, ChevronUp, Plus, Search, Settings2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAppStore } from '../../stores/app'
import { useSessions } from '../../api/queries'
import type { Session } from '../../api/types'
import { isRunningStatus, needsAttention, cn } from '../../lib/utils'
import { useT } from '../../lib/i18n'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import { ResizeHandle } from '../../components/ui/resize-handle'
import { Tooltip } from '../../components/ui/tooltip'
import { AgentCard } from './AgentCard'
import { NavItems } from './NavItems'
import { SessionRow } from './SessionRow'
import { useAgentTaskMap } from './agent-task-map'

type AgentFilter = 'all' | 'running' | 'idle' | 'offline'

export function Sidebar() {
  const t = useT()
  const navigate = useNavigate()
  const [showRecent, setShowRecent] = useState(false)
  const sessionsQuery = useSessions(false)
  const storeSessions = useAppStore((state) => state.sessions)
  const search = useAppStore((state) => state.search)
  const filter = useAppStore((state) => state.filter)
  const openDialog = useAppStore((state) => state.openDialog)
  const unread = useAppStore((state) => state.unread)
  const selectedSessionId = useAppStore((state) => state.selectedSessionId)
  const width = useAppStore((state) => state.prefs.sidebarWidth)
  const setPref = useAppStore((state) => state.setPref)
  const { agents, totalAgents, runningAgents, idleAgents } = useAgentTaskMap()

  const sessions = useMemo(
    () => (storeSessions.length ? storeSessions : (sessionsQuery.data ?? [])),
    [storeSessions, sessionsQuery.data],
  )

  const [agentSearch, setAgentSearch] = useState('')
  const [agentFilter, setAgentFilter] = useState<AgentFilter>('all')

  const filteredAgents = useMemo(() => {
    const term = agentSearch.trim().toLowerCase()
    return agents.filter((entry) => {
      const matchTerm =
        !term ||
        entry.agent.name.toLowerCase().includes(term) ||
        (entry.agent.description ?? '').toLowerCase().includes(term) ||
        (entry.agent.role ?? '').toLowerCase().includes(term)
      const matchFilter =
        agentFilter === 'all' ||
        (agentFilter === 'running' && entry.status === 'running') ||
        (agentFilter === 'idle' && (entry.status === 'idle' || entry.status === 'paused')) ||
        (agentFilter === 'offline' && entry.status === 'offline')
      return matchTerm && matchFilter
    })
  }, [agents, agentSearch, agentFilter])

  const recentSessions = useMemo(() => {
    const term = search.trim().toLowerCase()
    const filtered = sessions.filter((session) => {
      if (filter === 'all') return true
      if (filter === 'running') return isRunningStatus(session.status)
      return needsAttention(session.status) || (unread[session.id] ?? 0) > 0 || !session.workspace_path
    })
    if (!term) return filtered
    return filtered.filter((session) => {
      const haystack = `${session.name} ${session.model_snapshot?.display_name ?? ''} ${
        session.workspace_path ?? ''
      }`.toLowerCase()
      return haystack.includes(term)
    })
  }, [sessions, filter, unread, search])

  const openSession = (session: Session) => {
    useAppStore.getState().selectSession(session.id)
    navigate(`/workbench/${session.id}`)
  }

  const agentCounts = useMemo(() => ({
    all: totalAgents,
    running: runningAgents,
    idle: idleAgents,
    offline: agents.filter((a) => a.status === 'offline').length,
  }), [totalAgents, runningAgents, idleAgents, agents])

  return (
    <aside
      className="relative flex h-full shrink-0 flex-col border-r border-border bg-surface-1"
      style={{ width }}
      aria-label="AgentWorkbench"
    >
      {/* Brand header */}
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

      {/* Agent section */}
      <div className="mt-1 flex min-h-0 flex-1 flex-col border-t border-border pt-2">
        <div className="flex items-center justify-between px-3">
          <div className="flex items-baseline gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.16em] text-fg-subtle">
              {t('agent.employees')}
            </span>
            <span className="text-[10px] tabular-nums text-fg-subtle">{totalAgents}</span>
          </div>
          <div className="flex items-center gap-0.5">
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

        {/* Agent search */}
        <div className="px-3 pb-2 pt-2">
          <div className="relative">
            <Search
              size={13}
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-fg-subtle"
            />
            <Input
              value={agentSearch}
              onChange={(event) => setAgentSearch(event.target.value)}
              placeholder={t('agent.search')}
              className="h-8 pl-7 text-[var(--font-size-sm)]"
              aria-label={t('agent.search')}
            />
          </div>

          {/* Agent filters */}
          <div className="mt-2 flex items-center gap-1">
            {(
              [
                ['all', t('agent.filter.all')],
                ['running', t('agent.filter.running')],
                ['idle', t('agent.filter.idle')],
              ] as [AgentFilter, string][]
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => setAgentFilter(value)}
                className={cn(
                  'rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors',
                  agentFilter === value
                    ? 'bg-surface-3 text-fg'
                    : 'text-fg-subtle hover:bg-surface-2 hover:text-fg-muted',
                )}
              >
                {label}
                {agentCounts[value] > 0 ? (
                  <span className="ml-1 text-[10px] text-fg-subtle">{agentCounts[value]}</span>
                ) : null}
              </button>
            ))}
          </div>
        </div>

        {/* Agent list */}
        <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
          {filteredAgents.length === 0 ? (
            <div className="px-3 py-8 text-center text-[var(--font-size-xs)] leading-relaxed text-fg-subtle">
              {totalAgents === 0 ? t('session.emptyHint') : t('session.noMatch')}
            </div>
          ) : (
            <div className="flex flex-col gap-0.5">
              {filteredAgents.map((entry) => (
                <AgentCard
                  key={entry.agent.id}
                  agent={entry.agent}
                  sessions={entry.sessions}
                  tasks={entry.tasks}
                  status={entry.status}
                  runningCount={entry.runningCount}
                  active={false}
                  onSelect={() => {
                    // Selecting an agent opens its most recent session
                    const firstSession = entry.sessions[0]
                    if (firstSession) openSession(firstSession)
                  }}
                />
              ))}
            </div>
          )}

          {/* Recent sessions (collapsible) */}
          <button
            type="button"
            onClick={() => setShowRecent((v) => !v)}
            className="mt-2 flex w-full items-center gap-1.5 border-t border-border px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-fg-subtle transition-colors hover:text-fg-muted"
          >
            {showRecent ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
            {t('agent.recentSessions')}
            <span className="ml-auto normal-case tracking-normal text-[10px]">{sessions.length}</span>
          </button>
          {showRecent ? (
            <div className="mt-1 flex flex-col gap-0.5 pb-2">
              {recentSessions.length === 0 ? (
                <div className="px-3 py-2 text-[11px] text-fg-subtle">{t('common.none')}</div>
              ) : (
                recentSessions.slice(0, 20).map((session) => (
                  <SessionRow
                    key={session.id}
                    session={session}
                    active={session.id === selectedSessionId}
                    unreadCount={unread[session.id] ?? 0}
                    onOpen={openSession}
                  />
                ))
              )}
            </div>
          ) : null}
        </div>
      </div>

      {/* Footer */}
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
