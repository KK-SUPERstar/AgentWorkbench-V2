import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAgents, useGroups, useSessions, useTasks } from '../../api/queries'
import { useT } from '../../lib/i18n'
import { useAppStore } from '../../stores/app'
import { buildConsoleTasks, filterByPeriod } from './console-utils'
import { CreateTaskDock } from './CreateTaskDock'
import { TaskCard } from './TaskCard'
import { RecentDeliveries } from './RecentDeliveries'
import { PeriodSelect, periodRangeFor, type PeriodPreset } from './PeriodSelect'
import { AlertTriangle, Activity } from 'lucide-react'

export function ConsolePage() {
  const t = useT()
  const navigate = useNavigate()
  const tasks = useTasks()
  const sessions = useSessions(false)
  const agents = useAgents(false)
  const groups = useGroups()
  const unread = useAppStore((state) => state.unread)
  const [period, setPeriod] = useState<PeriodPreset>('today')
  const [customFrom, setCustomFrom] = useState(() => new Date(Date.now() - 6 * 86400000).toISOString().slice(0, 10))
  const [customTo, setCustomTo] = useState(() => new Date().toISOString().slice(0, 10))

  const agentNameById = useMemo(() => {
    const map = new Map<string, string>()
    for (const agent of agents.data ?? []) map.set(agent.id, agent.name)
    return map
  }, [agents.data])

  const entries = useMemo(
    () =>
      buildConsoleTasks({
        tasks: tasks.data ?? [],
        sessions: sessions.data ?? [],
        agents: agentNameById,
        groups: groups.data ?? [],
        unreadSessionIds: new Set(Object.keys(unread)),
      }),
    [tasks.data, sessions.data, agentNameById, groups.data, unread],
  )

  const range =
    period === 'custom'
      ? periodRangeFor('custom', { from: customFrom, to: customTo })
      : periodRangeFor(period)
  const periodEntries = useMemo(
    () => filterByPeriod(entries, range.from, range.to),
    [entries, range.from, range.to],
  )

  const needsAttention = periodEntries.filter((entry) => entry.reason)
  const running = periodEntries.filter((entry) => entry.task.status === 'running' || entry.task.status === 'queued')

  const stats = useMemo(() => {
    const total = periodEntries.length
    const completed = periodEntries.filter((entry) => entry.task.status === 'completed').length
    const runningCount = periodEntries.filter((entry) => entry.task.status === 'running' || entry.task.status === 'queued').length
    const attention = periodEntries.filter((entry) => entry.reason).length
    return { total, completed, runningCount, attention }
  }, [periodEntries])

  const openTask = (taskId: string) => navigate(`/tasks/${taskId}`)
  const openSession = (sessionId: string) => navigate(`/workbench/${sessionId}`)

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex max-w-[1180px] flex-col gap-4 px-[var(--page-pad)] py-5">
        <CreateTaskDock />

        {/* Stats strip */}
        <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {(
            [
              ['console.stat.total', stats.total, 'text-fg'],
              ['console.stat.running', stats.runningCount, 'text-accent'],
              ['console.stat.completed', stats.completed, 'text-success'],
              ['console.stat.attention', stats.attention, stats.attention > 0 ? 'text-warning' : 'text-fg'],
            ] as Array<[string, number, string]>
          ).map(([labelKey, value, tone]) => (
            <div key={labelKey} className="panel px-3 py-2.5">
              <p className="text-[10px] uppercase tracking-[0.14em] text-fg-subtle">{t(labelKey)}</p>
              <p className={`mt-0.5 text-xl font-semibold tabular-nums ${tone}`}>{value}</p>
            </div>
          ))}
        </section>

        {/* Current tasks: needs attention | running */}
        <section className="grid gap-4 lg:grid-cols-2">
          <div className="panel flex flex-col gap-3 px-4 py-4">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-fg">
                <AlertTriangle size={14} className="text-warning" />
                {t('console.needsAttention')}
                {needsAttention.length > 0 ? (
                  <span className="rounded-full bg-warning-dim px-1.5 py-0.5 text-[10px] font-semibold text-warning">
                    {needsAttention.length}
                  </span>
                ) : null}
              </h2>
            </div>
            {needsAttention.length === 0 ? (
              <p className="py-8 text-center text-[12px] text-fg-subtle">{t('console.needsAttentionEmpty')}</p>
            ) : (
              <div className="flex flex-col gap-2">
                {needsAttention.slice(0, 8).map((entry) => (
                  <TaskCard
                    key={entry.task.id}
                    entry={entry}
                    onOpen={openTask}
                    onOpenSession={entry.ownerSession ? openSession : undefined}
                  />
                ))}
              </div>
            )}
          </div>

          <div className="panel flex flex-col gap-3 px-4 py-4">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-fg">
                <Activity size={14} className="text-accent" />
                {t('console.running')}
                {running.length > 0 ? (
                  <span className="rounded-full bg-accent-dim px-1.5 py-0.5 text-[10px] font-semibold text-accent">
                    {running.length}
                  </span>
                ) : null}
              </h2>
            </div>
            {running.length === 0 ? (
              <p className="py-8 text-center text-[12px] text-fg-subtle">{t('console.runningEmpty')}</p>
            ) : (
              <div className="flex flex-col gap-2">
                {running.slice(0, 8).map((entry) => (
                  <TaskCard
                    key={entry.task.id}
                    entry={entry}
                    onOpen={openTask}
                    onOpenSession={entry.ownerSession ? openSession : undefined}
                  />
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Recent deliveries */}
        <section className="flex items-center justify-between gap-3">
          <h2 className="text-[14px] font-semibold text-fg">{t('console.recentTitle')}</h2>
          <PeriodSelect
            value={period}
            onChange={setPeriod}
            customFrom={customFrom}
            customTo={customTo}
            onCustomFromChange={setCustomFrom}
            onCustomToChange={setCustomTo}
          />
        </section>
        <RecentDeliveries
          periodEntries={periodEntries}
          onOpenTask={openTask}
          onOpenSession={openSession}
        />
      </div>
    </div>
  )
}