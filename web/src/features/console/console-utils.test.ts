import { describe, expect, it } from 'vitest'
import type { Group, Session, Task } from '../../api/types'
import {
  attentionReason,
  buildConsoleTasks,
  filterByPeriod,
  isRunningConsoleTask,
  isTerminalConsoleTask,
} from './console-utils'

const session = (id: string, agentId?: string): Session =>
  ({ id, name: id, status: 'idle', agent_id: agentId }) as Session

const task = (id: string, overrides: Partial<Task> = {}): Task =>
  ({
    id,
    title: id,
    status: 'draft',
    created_at: '2026-12-01T00:00:00.000Z',
    updated_at: '2026-12-01T00:00:00.000Z',
    ...overrides,
  }) as Task

const group = (id: string, overrides: Partial<Group> = {}): Group =>
  ({ id, name: id, status: 'idle', ...overrides }) as Group

describe('attentionReason', () => {
  it('flags budget-blocked pauses as approval', () => {
    const entry = task('t1', { status: 'paused', progress: { budget_blocked: true } })
    expect(attentionReason(entry, new Map())).toBe('approval')
  })

  it('flags plain pauses as awaiting info', () => {
    expect(attentionReason(task('t2', { status: 'paused' }), new Map())).toBe('info')
  })

  it('flags failures and recovery as intervention', () => {
    expect(attentionReason(task('t3', { status: 'failed' }), new Map())).toBe('intervention')
    expect(
      attentionReason(task('t4', { status: 'running', progress: { recovery_required: true } }), new Map()),
    ).toBe('intervention')
  })

  it('flags a running group without verdict as awaiting verdict', () => {
    const groupEntry = group('g1', { task_id: 't5', status: 'running', progress: { verdict: null } })
    expect(attentionReason(task('t5', { status: 'running' }), new Map([['t5', groupEntry]]))).toBe('verdict')
  })

  it('returns null for healthy running tasks', () => {
    expect(attentionReason(task('t6', { status: 'running' }), new Map())).toBeNull()
  })
})

describe('buildConsoleTasks', () => {
  it('joins tasks to owner sessions and agents without mixing concepts', () => {
    const sessionList = [session('s1', 'a1'), session('s2')]
    const tasks = [
      task('t1', { owner_session_id: 's1', status: 'running', updated_at: '2026-12-02T10:00:00.000Z' }),
      task('t2', { owner_session_id: 's2', status: 'completed' }),
    ]
    const entries = buildConsoleTasks({
      tasks,
      sessions: sessionList,
      agents: new Map([['a1', 'Agent One']]),
      groups: [],
      unreadSessionIds: new Set(['s1']),
    })
    expect(entries).toHaveLength(2)
    expect(entries[0].task.id).toBe('t1') // most recently updated first
    expect(entries[0].ownerAgentName).toBe('Agent One')
    expect(entries[0].isUnread).toBe(true)
    expect(entries[1].ownerAgentName).toBeNull()
  })

  it('sorts never-updated drafts last', () => {
    const entries = buildConsoleTasks({
      tasks: [task('old'), task('new', { updated_at: '2026-12-03T00:00:00.000Z' })],
      sessions: [],
      agents: new Map(),
      groups: [],
      unreadSessionIds: new Set(),
    })
    expect(entries.map((entry) => entry.task.id)).toEqual(['new', 'old'])
  })
})

describe('filterByPeriod', () => {
  it('keeps everything when no range is set', () => {
    const entries = buildConsoleTasks({
      tasks: [task('t1')],
      sessions: [],
      agents: new Map(),
      groups: [],
      unreadSessionIds: new Set(),
    })
    expect(filterByPeriod(entries, null, null)).toHaveLength(1)
  })

  it('drops tasks outside the range', () => {
    const entries = buildConsoleTasks({
      tasks: [
        task('in', { created_at: '2026-12-02T00:00:00.000Z', updated_at: '2026-12-02T00:00:00.000Z' }),
        task('out', { created_at: '2026-11-01T00:00:00.000Z', updated_at: '2026-11-01T00:00:00.000Z' }),
      ],
      sessions: [],
      agents: new Map(),
      groups: [],
      unreadSessionIds: new Set(),
    })
    const filtered = filterByPeriod(entries, '2026-12-01T00:00:00.000Z', '2026-12-03T00:00:00.000Z')
    expect(filtered.map((entry) => entry.task.id)).toEqual(['in'])
  })
})

describe('status classifiers', () => {
  it('classifies running states', () => {
    expect(isRunningConsoleTask(task('r', { status: 'running' }))).toBe(true)
    expect(isRunningConsoleTask(task('q', { status: 'queued' }))).toBe(true)
    expect(isRunningConsoleTask(task('c', { status: 'completed' }))).toBe(false)
  })

  it('classifies terminal states', () => {
    expect(isTerminalConsoleTask(task('c', { status: 'completed' }))).toBe(true)
    expect(isTerminalConsoleTask(task('x', { status: 'cancelled' }))).toBe(true)
    expect(isTerminalConsoleTask(task('f', { status: 'failed' }))).toBe(true)
    expect(isTerminalConsoleTask(task('r', { status: 'running' }))).toBe(false)
  })
})