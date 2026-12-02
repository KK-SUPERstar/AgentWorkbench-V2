import { describe, expect, it } from 'vitest'
import type { Json, LiveTurn, UnifiedMessage } from '../../api/types'
import type { MessageStatusEntry } from '../../stores/events'
import { buildTimeline, messageStatusKey, messageStatusTone } from './timeline'

function message(
  id: string,
  content: string,
  senderType: 'user' | 'agent',
  createdAt: string,
  status = 'created',
): UnifiedMessage {
  return {
    message_id: id,
    conversation_id: 'direct:s1',
    conversation_type: 'direct',
    sender_type: senderType,
    content,
    status,
    created_at: createdAt,
  }
}

function event(id: string, kind: string, createdAt: string, extra: Json = {}): Json {
  return { id, kind, created_at: createdAt, ...extra }
}

function liveTurn(patch: Partial<LiveTurn> = {}): LiveTurn {
  return {
    sessionId: 's1',
    turnId: 't1',
    text: '',
    tools: [],
    running: true,
    status: 'running',
    startedAt: Date.parse('2026-12-02T10:00:00Z'),
    ...patch,
  }
}

describe('buildTimeline', () => {
  it('merges tool_call and tool_result into one card by call id', () => {
    const rows = buildTimeline({
      messages: [],
      events: [
        event('e1', 'tool_call', '2026-12-02T10:00:01Z', {
          tool_name: 'read_file',
          status: 'running',
          payload: { call_id: 'c1', args: { path: 'a.txt' } },
        }),
        event('e2', 'tool_result', '2026-12-02T10:00:02Z', {
          tool_name: 'read_file',
          status: 'completed',
          payload: { call_id: 'c1', duration_ms: 12, exit_code: 0, result_text: 'hello' },
        }),
      ],
    })
    const tools = rows.filter((row) => row.kind === 'tool')
    expect(tools).toHaveLength(1)
    if (tools[0].kind !== 'tool') throw new Error('expected tool row')
    expect(tools[0].tool.status).toBe('completed')
    expect(tools[0].tool.args).toContain('a.txt')
    expect(tools[0].tool.result).toBe('hello')
    expect(tools[0].tool.durationMs).toBe(12)
    expect(tools[0].at).toBe('2026-12-02T10:00:02Z')
  })

  it('drops derived command events that duplicate the run_command card', () => {
    const args = { command: 'pytest -q' }
    const rows = buildTimeline({
      messages: [],
      events: [
        event('e1', 'tool_call', '2026-12-02T10:00:01Z', {
          tool_name: 'run_command',
          status: 'running',
          payload: { call_id: 'c1', args },
        }),
        event('e2', 'tool_result', '2026-12-02T10:00:02Z', {
          tool_name: 'run_command',
          status: 'completed',
          payload: { call_id: 'c1', exit_code: 0, stdout: '1 passed' },
        }),
        event('e3', 'command', '2026-12-02T10:00:02Z', {
          tool_name: 'run_command',
          status: 'completed',
          payload: { command: 'pytest -q', exit_code: 0, stdout: '1 passed' },
        }),
      ],
    })
    expect(rows.filter((row) => row.kind === 'tool')).toHaveLength(1)
  })

  it('keeps standalone command events when no tool card exists', () => {
    const rows = buildTimeline({
      messages: [],
      events: [
        event('e1', 'command', '2026-12-02T10:00:01Z', {
          tool_name: 'run_command',
          status: 'completed',
          payload: { command: 'dir', exit_code: 0, stdout: 'a b' },
        }),
      ],
    })
    expect(rows).toHaveLength(1)
    if (rows[0].kind !== 'tool') throw new Error('expected tool row')
    expect(rows[0].tool.name).toBe('run_command')
    expect(rows[0].tool.args).toBe('dir')
    expect(rows[0].tool.result).toBe('a b')
  })

  it('renders real file_change and test_result cards', () => {
    const rows = buildTimeline({
      messages: [],
      events: [
        event('e1', 'file_change', '2026-12-02T10:00:01Z', {
          tool_name: 'write_file',
          status: 'completed',
          payload: { path: 'src/app.py', added: 4, removed: 1, patch: '+new\n-old' },
        }),
        event('e2', 'test_result', '2026-12-02T10:00:02Z', {
          tool_name: 'run_command',
          status: 'completed',
          payload: { command: 'pytest -q', exit_code: 0 },
        }),
      ],
    })
    const diff = rows.find((row) => row.kind === 'diff')
    const test = rows.find((row) => row.kind === 'test')
    expect(diff?.kind === 'diff' && diff.diff.path).toBe('src/app.py')
    expect(diff?.kind === 'diff' && diff.diff.added).toBe(4)
    expect(test?.kind === 'test' && test.test.summary).toBe('pytest -q')
    expect(test?.kind === 'test' && test.test.exitCode).toBe(0)
  })

  it('sorts messages and events by timestamp', () => {
    const rows = buildTimeline({
      messages: [
        message('m2', 'second', 'agent', '2026-12-02T10:00:03Z'),
        message('m1', 'first', 'user', '2026-12-02T10:00:01Z'),
      ],
      events: [
        event('e1', 'tool_call', '2026-12-02T10:00:02Z', {
          tool_name: 'read_file',
          payload: { call_id: 'c1' },
        }),
      ],
    })
    expect(rows.map((row) => row.key)).toEqual(['msg:m1', 'tool:c1', 'msg:m2'])
  })

  it('applies message status overrides from message events', () => {
    const override: MessageStatusEntry = {
      messageId: 'm1',
      status: 'completed',
      updatedAt: Date.now(),
    }
    const rows = buildTimeline({
      messages: [message('m1', 'done', 'agent', '2026-12-02T10:00:01Z')],
      events: [],
      statusOverrides: { m1: override },
    })
    expect(rows[0].kind === 'message' && rows[0].message.status).toBe('completed')
  })

  it('shows a live row only while it is not persisted yet', () => {
    const persisted = buildTimeline({
      messages: [message('m1', 'final answer', 'agent', '2026-12-02T10:00:01Z', 'completed')],
      events: [],
      live: liveTurn({ text: 'final answer', running: false, status: 'completed' }),
    })
    expect(persisted.some((row) => row.kind === 'message' && row.message.live)).toBe(false)

    const streaming = buildTimeline({
      messages: [],
      events: [],
      live: liveTurn({ text: 'partial' }),
    })
    expect(streaming.some((row) => row.kind === 'message' && row.message.live)).toBe(true)
  })

  it('keeps a thinking row when the live turn has no text yet', () => {
    const rows = buildTimeline({
      messages: [],
      events: [],
      live: liveTurn({ text: '', running: true }),
    })
    const live = rows.find((row) => row.kind === 'message' && row.message.live)
    expect(live?.kind === 'message' && live.message.content).toBe('')
    expect(live?.kind === 'message' && live.message.running).toBe(true)
  })

  it('adds in-flight live tools only when events have not caught up', () => {
    const rows = buildTimeline({
      messages: [],
      events: [
        event('e1', 'tool_call', '2026-12-02T10:00:01Z', {
          tool_name: 'read_file',
          payload: { call_id: 'c1' },
        }),
      ],
      live: liveTurn({
        tools: [
          { callId: 'c1', name: 'read_file', args: {}, status: 'running' },
          { callId: 'c2', name: 'write_file', args: { path: 'b' }, status: 'running' },
        ],
      }),
    })
    const tools = rows.filter((row) => row.kind === 'tool')
    expect(tools).toHaveLength(2)
    expect(tools.some((row) => row.kind === 'tool' && row.tool.callId === 'c2')).toBe(true)
  })

  it('maps message status labels and tones', () => {
    expect(messageStatusKey('completed')).toBe('message.status.completed')
    expect(messageStatusKey('weird')).toBe('message.status.unknown')
    expect(messageStatusTone('processing')).toBe('accent')
    expect(messageStatusTone('failed')).toBe('danger')
    expect(messageStatusTone('completed')).toBe('success')
  })
})
