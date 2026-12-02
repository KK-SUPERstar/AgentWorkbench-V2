import type { Group, Session, Task } from '../../api/types'

export type AttentionReason =
  | 'approval' // 等待审批（预算阻断暂停）
  | 'info' // 等待补充信息
  | 'intervention' // 需要人工介入（失败/需恢复）
  | 'verdict' // 等待验收

export interface ConsoleTask {
  task: Task
  ownerSession: Session | null
  ownerAgentName: string | null
  groupNames: string[]
  reason: AttentionReason | null
  isUnread: boolean
}

export interface ConsoleTaskFilter {
  from?: string | null
  to?: string | null
}

const RUNNING_STATUSES = new Set(['running', 'queued', 'tool'])
const TERMINAL_STATUSES = new Set(['completed', 'cancelled', 'failed'])

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

/** A task needs a human decision: budget-blocked pause, other pause, failure,
 * recovery-required, or an unfinished group waiting for verdict. */
export function attentionReason(
  task: Task,
  groupForTask: Map<string, Group>,
): AttentionReason | null {
  const progress = asRecord(task.progress)
  if (progress?.recovery_required === true) return 'intervention'
  if (progress?.budget_blocked === true) return 'approval'
  if (task.status === 'paused') return 'info'
  if (task.status === 'failed') return 'intervention'
  // Group-linked task still collaborating without a verdict → awaiting acceptance
  const group = groupForTask.get(task.id)
  if (group && group.status === 'running' && group.progress && group.progress.verdict == null) {
    return 'verdict'
  }
  return null
}

export function buildConsoleTasks(args: {
  tasks: Task[]
  sessions: Session[]
  agents: Map<string, string>
  groups: Group[]
  unreadSessionIds: Set<string>
}): ConsoleTask[] {
  const { tasks, sessions, agents, groups, unreadSessionIds } = args
  const sessionById = new Map(sessions.map((session) => [session.id, session]))
  const groupForTask = new Map(groups.filter((group) => group.task_id).map((group) => [group.task_id as string, group]))

  return tasks
    .map((task): ConsoleTask => {
      const ownerSession = task.owner_session_id ? sessionById.get(task.owner_session_id) ?? null : null
      const ownerAgentName = ownerSession?.agent_id ? agents.get(ownerSession.agent_id) ?? null : null
      return {
        task,
        ownerSession,
        ownerAgentName,
        groupNames: groups.filter((group) => group.task_id === task.id).map((group) => group.name),
        reason: attentionReason(task, groupForTask),
        isUnread: Boolean(ownerSession && unreadSessionIds.has(ownerSession.id)),
      }
    })
    .sort((left, right) => {
      // Most recently active first; never-active drafts fall to the bottom.
      const leftTime = Date.parse(left.task.updated_at ?? left.task.created_at ?? '') || 0
      const rightTime = Date.parse(right.task.updated_at ?? right.task.created_at ?? '') || 0
      return rightTime - leftTime
    })
}

export function filterByPeriod(tasks: ConsoleTask[], from?: string | null, to?: string | null): ConsoleTask[] {
  if (!from && !to) return tasks
  const fromMs = from ? Date.parse(from) : -Infinity
  const toMs = to ? Date.parse(to) : Infinity
  if (Number.isNaN(fromMs) || Number.isNaN(toMs)) return tasks
  return tasks.filter((entry) => {
    const when = entry.task.updated_at ?? entry.task.created_at ?? ''
    if (!when) return false
    const ms = Date.parse(when)
    return Number.isFinite(ms) && ms >= fromMs && ms <= toMs
  })
}

export function isRunningConsoleTask(task: Task): boolean {
  return RUNNING_STATUSES.has(task.status)
}

export function isTerminalConsoleTask(task: Task): boolean {
  return TERMINAL_STATUSES.has(task.status)
}