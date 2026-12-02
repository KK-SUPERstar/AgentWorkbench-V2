import { ArrowRight, CheckCircle2, Clock, Wrench } from 'lucide-react'
import type { ConsoleTask } from './console-utils'
import { isRunningConsoleTask } from './console-utils'
import { useT } from '../../lib/i18n'
import { formatTime } from '../../lib/utils'
import { Badge } from '../../components/ui/badge'
import { taskStatusTone } from '../tasks/task-utils'

const REASON_LABEL_KEY: Record<string, string> = {
  approval: 'console.reason.approval',
  info: 'console.reason.info',
  intervention: 'console.reason.intervention',
  verdict: 'console.reason.verdict',
}

export function TaskCard({
  entry,
  onOpen,
  onOpenSession,
}: {
  entry: ConsoleTask
  onOpen: (taskId: string) => void
  onOpenSession?: (sessionId: string) => void
}) {
  const t = useT()
  const { task, ownerAgentName, groupNames, reason, ownerSession } = entry
  const phase = typeof task.progress?.phase === 'string' ? (task.progress.phase as string) : null

  return (
    <button
      type="button"
      onClick={() => onOpen(task.id)}
      className="flex w-full flex-col gap-1.5 rounded-lg border border-border bg-surface-1 px-3 py-2.5 text-left transition-colors hover:border-border-strong hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-border)]"
    >
      <div className="flex items-start justify-between gap-2">
        <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-fg">
          {task.title || t('console.task.untitled')}
        </span>
        <Badge variant={taskStatusTone(task.status)} className="shrink-0">
          {t(`status.${task.status || 'idle'}`)}
        </Badge>
      </div>

      {task.goal ? (
        <p className="line-clamp-2 text-[11px] leading-relaxed text-fg-muted">{task.goal}</p>
      ) : null}

      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] text-fg-subtle">
        {ownerAgentName ? (
          <span className="flex items-center gap-1">
            <span className="size-3.5 rounded-full bg-accent-dim text-accent">AI</span>
            {ownerAgentName}
          </span>
        ) : null}
        {groupNames.map((name) => (
          <Badge key={name} variant="neutral" className="text-[10px]">
            {name}
          </Badge>
        ))}
        {reason ? (
          <Badge variant="warning" className="text-[10px]">
            {t(REASON_LABEL_KEY[reason])}
          </Badge>
        ) : null}
      </div>

      <div className="mt-0.5 flex items-center justify-between gap-2 text-[10px] text-fg-subtle">
        <span className="flex items-center gap-1">
          <Clock size={10} />
          {task.started_at ? `开始 ${formatTime(task.started_at)}` : t('console.notStarted')}
          {task.updated_at ? ` · 更新 ${formatTime(task.updated_at)}` : ''}
        </span>
        {phase ? (
          <span className="flex items-center gap-1">
            <Wrench size={10} />
            {phase}
          </span>
        ) : null}
      </div>

      <div className="mt-1 flex items-center justify-between border-t border-border pt-1.5">
        <span className="flex items-center gap-1 text-[10px] text-fg-muted">
          {task.status === 'completed' ? <CheckCircle2 size={11} className="text-success" /> : null}
          {task.status === 'failed' ? <CheckCircle2 size={11} className="text-danger" /> : null}
          {task.status === 'paused' ? <Clock size={11} className="text-warning" /> : null}
          {isRunningConsoleTask(task) ? <span className="pulse-live size-1.5 rounded-full bg-accent" /> : null}
        </span>
        <span className="flex items-center gap-2 text-[11px] font-medium text-accent">
          {t('console.viewProgress')}
          <ArrowRight size={11} />
        </span>
      </div>

      {onOpenSession && ownerSession ? (
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation()
            onOpenSession(ownerSession.id)
          }}
          className="self-start rounded-md px-1.5 py-0.5 text-[10px] text-fg-subtle transition-colors hover:bg-surface-3 hover:text-fg"
        >
          {t('console.openSession')}
        </button>
      ) : null}
    </button>
  )
}