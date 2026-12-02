import { useMemo } from 'react'
import { useAgents } from '../../api/queries'
import { useSessions } from '../../api/queries'
import { useTasks } from '../../api/queries'
import type { AgentProfile, Session, Task } from '../../api/types'

export type AgentStatus = 'running' | 'paused' | 'waiting_approval' | 'failed' | 'idle' | 'offline'

export interface AgentTaskEntry {
  task: Task
  session: Session | null
}

export interface AgentTaskMap {
  agents: Array<{
    agent: AgentProfile
    sessions: Session[]
    tasks: AgentTaskEntry[]
    status: AgentStatus
    runningCount: number
  }>
  totalAgents: number
  runningAgents: number
  idleAgents: number
}

/**
 * Aggregates tasks per agent by joining: agents → sessions (agent_id) → tasks (owner_session_id).
 * Agent status is derived from task states, NOT from session online state.
 * - running: any task with status "running"
 * - paused: any task with status "paused" (not budget-blocked)
 * - waiting_approval: any task paused with progress.budget_blocked
 * - failed: any task with recovery_required or error in progress
 * - idle: has sessions but no active tasks
 * - offline: no sessions at all
 */
export function useAgentTaskMap(): AgentTaskMap {
  const agents = useAgents(false)
  const sessions = useSessions(false)
  const tasks = useTasks()

  return useMemo(() => {
    const agentList = agents.data ?? []
    const sessionList = sessions.data ?? []
    const taskList = tasks.data ?? []

    // Build session → agent lookup
    const sessionsByAgent = new Map<string, Session[]>()
    for (const session of sessionList) {
      const aid = session.agent_id
      if (!aid) continue
      const list = sessionsByAgent.get(aid) ?? []
      list.push(session)
      sessionsByAgent.set(aid, list)
    }

    // Build task → session lookup
    const sessionById = new Map<string, Session>()
    for (const session of sessionList) {
      sessionById.set(session.id, session)
    }

    // Group tasks by owner session
    const tasksBySession = new Map<string, Task[]>()
    for (const task of taskList) {
      if (!task.owner_session_id) continue
      const list = tasksBySession.get(task.owner_session_id) ?? []
      list.push(task)
      tasksBySession.set(task.owner_session_id, list)
    }

    const result: AgentTaskMap = {
      agents: [],
      totalAgents: agentList.length,
      runningAgents: 0,
      idleAgents: 0,
    }

    for (const agent of agentList) {
      const agentSessions = sessionsByAgent.get(agent.id) ?? []
      const agentTaskEntries: AgentTaskEntry[] = []

      for (const session of agentSessions) {
        const sessionTasks = tasksBySession.get(session.id) ?? []
        for (const task of sessionTasks) {
          agentTaskEntries.push({ task, session })
        }
      }

      // Derive status from tasks
      let status: AgentStatus
      let runningCount = 0

      if (agentSessions.length === 0) {
        status = 'offline'
      } else {
        const activeTasks = agentTaskEntries.filter(
          (e) => e.task.status === 'running' || e.task.status === 'paused',
        )
        const failedTasks = agentTaskEntries.filter(
          (e) =>
            e.task.progress?.recovery_required === true ||
            e.task.progress?.error != null ||
            e.task.status === 'failed',
        )
        const waitingApproval = agentTaskEntries.some(
          (e) =>
            e.task.status === 'paused' &&
            (e.task.progress as Record<string, unknown> | undefined)?.budget_blocked === true,
        )

        if (failedTasks.length > 0) {
          status = 'failed'
        } else if (waitingApproval) {
          status = 'waiting_approval'
        } else if (activeTasks.some((e) => e.task.status === 'running')) {
          status = 'running'
          runningCount = activeTasks.filter((e) => e.task.status === 'running').length
        } else if (activeTasks.some((e) => e.task.status === 'paused')) {
          status = 'paused'
        } else {
          status = 'idle'
        }
      }

      if (status === 'running') result.runningAgents += 1
      if (status === 'idle') result.idleAgents += 1

      result.agents.push({
        agent,
        sessions: agentSessions,
        tasks: agentTaskEntries,
        status,
        runningCount,
      })
    }

    return result
  }, [agents.data, sessions.data, tasks.data])
}
