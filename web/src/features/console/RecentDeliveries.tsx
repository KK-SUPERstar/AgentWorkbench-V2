import { Inbox } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import type { ConsoleTask } from './console-utils'
import { isTerminalConsoleTask } from './console-utils'
import { useT } from '../../lib/i18n'
import { Badge } from '../../components/ui/badge'
import { taskStatusTone } from '../tasks/task-utils'

type Tab = 'recent' | 'unread' | 'all'

export function RecentDeliveries({
  periodEntries,
  onOpenTask,
  onOpenSession,
}: {
  periodEntries: ConsoleTask[]
  onOpenTask: (taskId: string) => void
  onOpenSession?: (sessionId: string) => void
}) {
  const t = useT()
  const navigate = useNavigate()
  const [tab, setTab] = useState<Tab>('recent')

  const shown = useMemo(() => {
    if (tab === 'all') return periodEntries
    if (tab === 'unread') return periodEntries.filter((entry) => entry.isUnread)
    return periodEntries.filter((entry) => isTerminalConsoleTask(entry.task))
  }, [tab, periodEntries])

  return (
    <section className="panel flex flex-col gap-3 px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-0.5">
          {(
            [
              ['recent', t('console.recentTab.recent')],
              ['unread', t('console.recentTab.unread')],
              ['all', t('console.recentTab.all')],
            ] as [Tab, string][]
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setTab(value)}
              className={
                'rounded-md px-2.5 py-1 text-[12px] font-medium transition-colors ' +
                (tab === value ? 'bg-surface-3 text-fg' : 'text-fg-muted hover:text-fg')
              }
              aria-pressed={tab === value}
            >
              {label}
              {tab === value ? ` ${periodEntries.length}` : ''}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => navigate('/tasks')}
          className="text-[11px] text-fg-subtle transition-colors hover:text-fg"
        >
          {t('console.viewAllTasks')}
        </button>
      </div>

      {shown.length === 0 ? (
        <div className="flex flex-col items-center gap-2 py-10 text-center">
          <Inbox size={22} className="text-fg-subtle" />
          <p className="text-[12px] text-fg-subtle">{t('console.recentEmpty')}</p>
        </div>
      ) : (
        <div className="flex flex-col divide-y divide-border">
          {shown.slice(0, 12).map((entry) => (
            <button
              key={entry.task.id}
              type="button"
              onClick={() => onOpenTask(entry.task.id)}
              className="flex items-center gap-3 py-2.5 text-left transition-colors hover:bg-surface-2 first:pt-0 last:pb-0"
            >
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2">
                  <span className="truncate text-[13px] font-medium text-fg">{entry.task.title || t('console.task.untitled')}</span>
                  <Badge variant={taskStatusTone(entry.task.status)} className="shrink-0 text-[10px]">
                    {t(`status.${entry.task.status || 'idle'}`)}
                  </Badge>
                  {entry.isUnread ? (
                    <span className="size-1.5 shrink-0 rounded-full bg-accent" aria-label={t('console.unread')} />
                  ) : null}
                </span>
                <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-fg-subtle">
                  {entry.ownerAgentName ? <span>{entry.ownerAgentName}</span> : null}
                  {entry.groupNames.map((name) => (
                    <span key={name}>· {name}</span>
                  ))}
                  <span>
                    · {new Date(entry.task.created_at ?? '').toLocaleDateString()}
                    {entry.task.ended_at
                      ? ` → ${new Date(entry.task.ended_at).toLocaleDateString()}`
                      : ''}
                  </span>
                </span>
                {entry.task.progress?.summary ? (
                  <span className="mt-0.5 block truncate text-[11px] text-fg-muted">
                    {String(entry.task.progress.summary)}
                  </span>
                ) : null}
              </span>
              {entry.ownerSession && onOpenSession ? (
                <span className="shrink-0 text-[10px] text-fg-subtle">{entry.ownerSession.name}</span>
              ) : null}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}