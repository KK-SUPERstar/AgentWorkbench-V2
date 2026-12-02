import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bot } from 'lucide-react'
import type { AgentProfile, Session } from '../../api/types'
import type { AgentStatus, AgentTaskEntry } from './agent-task-map'
import { useT } from '../../lib/i18n'
import { cn } from '../../lib/utils'

const AVATAR_COLORS = [
  'bg-green-500/30 text-green-300',
  'bg-blue-500/30 text-blue-300',
  'bg-purple-500/30 text-purple-300',
  'bg-orange-500/30 text-orange-300',
  'bg-pink-500/30 text-pink-300',
  'bg-cyan-500/30 text-cyan-300',
]

function avatarColor(name: string): string {
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash)
  return AVATAR_COLORS[Math.abs(hash) % AVATAR_COLORS.length]
}

function statusTone(status: AgentStatus): string {
  switch (status) {
    case 'running':
      return 'bg-success'
    case 'paused':
      return 'bg-warning'
    case 'waiting_approval':
      return 'bg-warning'
    case 'failed':
      return 'bg-danger'
    default:
      return 'bg-fg-subtle'
  }
}

function taskStatusLabel(t: ReturnType<typeof useT>, status: string): string {
  if (status === 'running') return t('agent.taskRunning')
  if (status === 'paused') return t('agent.taskPaused')
  if (status === 'completed') return t('agent.taskCompleted')
  if (status === 'cancelled') return t('agent.taskCancelled')
  if (status === 'draft') return t('agent.taskDraft')
  return status
}

export function AgentCard({
  agent,
  tasks,
  status,
  runningCount,
  active,
  onSelect,
}: {
  agent: AgentProfile
  sessions: Session[]
  tasks: AgentTaskEntry[]
  status: AgentStatus
  runningCount: number
  active: boolean
  onSelect: (agent: AgentProfile) => void
}) {
  const t = useT()
  const navigate = useNavigate()
  const [popoverOpen, setPopoverOpen] = useState(false)
  const color = avatarColor(agent.name)
  const tone = statusTone(status)

  const openSession = (sessionId: string) => {
    navigate(`/workbench/${sessionId}`)
  }

  return (
    <div
      className={cn(
        'group relative flex items-center gap-2.5 rounded-lg px-2.5 py-2 transition-colors',
        active ? 'bg-surface-3 ring-1 ring-accent-border' : 'hover:bg-surface-2',
      )}
      onMouseEnter={() => setPopoverOpen(true)}
      onMouseLeave={() => setPopoverOpen(false)}
      onClick={() => onSelect(agent)}
    >
      <div className="relative flex-shrink-0">
        <div className={cn('flex size-9 items-center justify-center rounded-full text-sm font-bold', color)}>
          <Bot size={16} />
        </div>
        <span
          className={cn(
            'absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full border-2 border-surface-1',
            tone,
            status === 'running' && 'pulse-live',
          )}
        />
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="truncate text-[13px] font-semibold text-fg">{agent.name}</span>
          {runningCount > 0 ? (
            <span className="flex items-center gap-1 rounded-full bg-success px-1.5 py-0.5 text-[10px] font-semibold text-[#0a1f12]">
              {runningCount} {t('agent.taskCount')}
            </span>
          ) : null}
        </div>
        {agent.description ? (
          <div className="mt-0.5 truncate text-[11px] text-fg-subtle">{agent.description}</div>
        ) : null}
      </div>

      {/* Task popover */}
      {popoverOpen ? (
        <div
          className="absolute left-0 top-full z-50 mt-1 w-[280px] rounded-xl border border-border bg-surface-raised p-3 shadow-[var(--shadow-2)]"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold text-fg">{agent.name}</span>
            <span className="text-[10px] text-fg-subtle">
              {tasks.length > 0 ? `${tasks.length} ${t('agent.taskCount')}` : ''}
            </span>
          </div>
          {tasks.length === 0 ? (
            <div className="py-3 text-center text-[11px] text-fg-subtle">
              {t('agent.noTasks')}
            </div>
          ) : (
            <div className="flex flex-col gap-1.5">
              {tasks.slice(0, 8).map((entry) => (
                <button
                  key={entry.task.id}
                  type="button"
                  className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-surface-2"
                  onClick={() => {
                    if (entry.session) openSession(entry.session.id)
                    setPopoverOpen(false)
                  }}
                >
                  <span
                    className={cn(
                      'mt-1 size-2 shrink-0 rounded-full',
                      entry.task.status === 'running'
                        ? 'bg-success'
                        : entry.task.status === 'paused'
                          ? 'bg-warning'
                          : entry.task.status === 'completed'
                            ? 'bg-info'
                            : entry.task.status === 'failed'
                              ? 'bg-danger'
                              : 'bg-fg-subtle',
                    )}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[11px] font-medium text-fg">{entry.task.title}</div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-fg-subtle">
                      <span>{taskStatusLabel(t, entry.task.status)}</span>
                      {entry.session ? (
                        <>
                          <span>ﾷ</span>
                          <span className="truncate">{entry.session.name}</span>
                        </>
                      ) : null}
                    </div>
                  </div>
                </button>
              ))}
              {tasks.length > 8 ? (
                <div className="pt-1 text-center text-[10px] text-fg-subtle">
                  {t('agent.moreTasks', { count: tasks.length - 8 })}
                </div>
              ) : null}
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}
