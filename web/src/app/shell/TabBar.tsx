import { Plus, X } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useT } from '../../lib/i18n'
import { cn, isRunningStatus } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import { Button } from '../../components/ui/button'
import { Tooltip } from '../../components/ui/tooltip'

export function TabBar() {
  const t = useT()
  const navigate = useNavigate()
  const location = useLocation()
  const sessions = useAppStore((state) => state.sessions)
  const groups = useAppStore((state) => state.groups)
  const openTabs = useAppStore((state) => state.openTabs)
  const selectedId = useAppStore((state) => state.selectedSessionId)
  const selectSession = useAppStore((state) => state.selectSession)
  const closeTab = useAppStore((state) => state.closeTab)
  const openDialog = useAppStore((state) => state.openDialog)

  const activeFromPath = location.pathname.startsWith('/workbench/')
    ? decodeURIComponent(location.pathname.slice('/workbench/'.length))
    : selectedId
  const tabs = openTabs
    .map((id) => {
      const session = sessions.find((s) => s.id === id)
      if (session) return { id, name: session.name, type: 'task' as const, running: isRunningStatus(session.status) }
      const group = groups.find((g) => g.id === id)
      if (group) return { id, name: group.name, type: 'group' as const, running: false }
      return null
    })
    .filter((t): t is NonNullable<typeof t> => Boolean(t))

  const open = (id: string) => {
    selectSession(id)
    navigate(`/workbench/${id}`)
  }

  const close = (id: string) => {
    const remaining = openTabs.filter((tab) => tab !== id)
    closeTab(id)
    if (id === activeFromPath) {
      const next = remaining[remaining.length - 1]
      if (next) navigate(`/workbench/${next}`)
      else navigate('/workbench')
    }
  }

  if (tabs.length === 0) {
    return (
      <div className="flex h-9 shrink-0 items-center gap-2 border-b border-border bg-surface-1/50 px-3">
        <span className="text-[11px] text-fg-subtle">{t('chat.empty.title')}</span>
        <Button size="sm" variant="ghost" className="h-6 px-2 text-[11px]" onClick={() => openDialog('new-session')}>
          <Plus size={12} /> {t('session.new')}
        </Button>
      </div>
    )
  }

  return (
    <div className="flex h-9 shrink-0 items-stretch gap-1 overflow-x-auto border-b border-border bg-surface-1/50 px-2">
      {tabs.map((tab) => {
        const active = tab.id === activeFromPath
        return (
          <div
            key={tab.id}
            className={cn(
              'group relative flex max-w-[220px] shrink-0 items-center gap-1.5 self-center rounded-md border px-2 py-1 transition-colors',
              active
                ? 'border-border bg-surface-3 text-fg'
                : 'border-transparent text-fg-muted hover:bg-surface-2 hover:text-fg',
            )}
          >
            <button
              type="button"
              onClick={() => open(tab.id)}
              className="flex min-w-0 items-center gap-1.5 text-left"
            >
              <span
                className={cn(
                  'size-1.5 shrink-0 rounded-full',
                  tab.running ? 'bg-accent pulse-live' : 'bg-fg-subtle/60',
                )}
              />
              <span className="truncate text-[var(--font-size-sm)]">{tab.name || t('common.unknown')}</span>
              {tab.type === 'group' ? (
                <span className="shrink-0 rounded bg-accent-dim px-1 text-[9px] font-medium text-accent">
                  {t('nav.groups')}
                </span>
              ) : null}
            </button>
            <button
              type="button"
              onClick={() => close(tab.id)}
              className="flex size-4 shrink-0 items-center justify-center rounded text-fg-subtle opacity-0 hover:bg-surface-4 hover:text-fg group-hover:opacity-100 focus-visible:opacity-100"
              aria-label={t('session.tabs.close')}
            >
              <X size={11} />
            </button>
          </div>
        )
      })}
      <Tooltip content={t('session.new')}>
        <Button
          size="icon-xs"
          variant="ghost"
          className="my-auto ml-0.5"
          onClick={() => openDialog('new-session')}
          aria-label={t('session.new')}
        >
          <Plus />
        </Button>
      </Tooltip>
    </div>
  )
}
