import type { Json, LiveTurn, UnifiedMessage } from '../../api/types'
import type { MessageStatusEntry } from '../../stores/events'
import type { Tone } from '../../components/ui/badge'

export interface ToolRowData {
  callId: string
  name: string
  status: string
  args: string
  result: string
  durationMs?: number | null
  exitCode?: number | null
  error?: string | null
}

export interface DiffRowData {
  path: string
  patch: string
  status: string
  added?: number | null
  removed?: number | null
}

export interface TestRowData {
  summary: string
  passed?: number | null
  failed?: number | null
  exitCode?: number | null
  status: string
}

export interface MessageRowData {
  message?: UnifiedMessage
  live?: boolean
  content: string
  isUser: boolean
  status: string
  running?: boolean
  createdAt?: string | null
  turnId?: string | null
}

export type TimelineRow =
  | { key: string; kind: 'message'; at: string; message: MessageRowData }
  | { key: string; kind: 'tool'; at: string; tool: ToolRowData }
  | { key: string; kind: 'diff'; at: string; diff: DiffRowData }
  | { key: string; kind: 'test'; at: string; test: TestRowData }

interface BuildInput {
  messages: UnifiedMessage[]
  events: Json[]
  live?: LiveTurn
  statusOverrides?: Record<string, MessageStatusEntry>
  now?: string
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : value == null ? '' : String(value)
}

function asNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function asJson(value: unknown): Json {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Json) : {}
}

/** Readable, bounded text for tool args/results; never fabricates values. */
export function displayValue(value: unknown, max = 4_000): string {
  if (value == null || value === '') return ''
  let text: string
  if (typeof value === 'string') text = value
  else {
    try {
      text = JSON.stringify(value, null, 2)
    } catch {
      text = String(value)
    }
  }
  return text.length > max ? `${text.slice(0, max)}\n…` : text
}

function toolResultText(payload: Json): string {
  const direct = asString(payload.result_text) || asString(payload.stdout)
  if (direct) return displayValue(direct)
  const stderr = asString(payload.stderr)
  if (stderr) return displayValue(stderr)
  return displayValue(payload.error)
}

/**
 * Build the merged conversation timeline exactly from backend truth:
 * persisted unified messages + execution events + the live WS overlay.
 * Pure so ordering and de-duplication are unit-testable.
 */
export function buildTimeline({
  messages,
  events,
  live,
  statusOverrides = {},
  now = new Date().toISOString(),
}: BuildInput): TimelineRow[] {
  const rows: TimelineRow[] = []
  const seen = new Set<string>()

  for (const message of messages) {
    const key = `msg:${message.message_id}`
    if (seen.has(message.message_id)) continue
    seen.add(message.message_id)
    const override = statusOverrides[message.message_id]
    rows.push({
      key,
      kind: 'message',
      at: message.created_at ?? '',
      message: {
        message,
        content: message.content ?? '',
        isUser: message.sender_type === 'user',
        status: override?.status ?? message.status ?? 'created',
        createdAt: message.created_at,
        turnId: message.source_turn_id,
      },
    })
  }

  const tools = new Map<string, { at: string; data: ToolRowData }>()
  const commands: { at: string; id: string; payload: Json; status: string; name: string }[] = []

  for (const event of events) {
    const kind = asString(event.kind)
    const payload = asJson(event.payload)
    const at = asString(event.created_at)
    const toolName = asString(event.tool_name)
    const status = asString(event.status)

    if (kind === 'tool_call' || kind === 'tool_result') {
      const callId = asString(payload.call_id) || `evt:${asString(event.id)}`
      const existing = tools.get(callId)
      const args = displayValue(payload.args)
      const result = toolResultText(payload)
      const next: ToolRowData = {
        callId,
        name: toolName || existing?.data.name || 'tool',
        status: kind === 'tool_result' ? status || 'completed' : status || 'running',
        args: args || existing?.data.args || '',
        result: result || existing?.data.result || '',
        durationMs: asNumber(payload.duration_ms) ?? existing?.data.durationMs ?? null,
        exitCode: asNumber(payload.exit_code) ?? existing?.data.exitCode ?? null,
        error: asString(payload.error) || existing?.data.error || null,
      }
      tools.set(callId, { at: at || existing?.at || '', data: next })
      continue
    }

    if (kind === 'command') {
      commands.push({
        at,
        id: asString(event.id),
        payload,
        status,
        name: toolName || 'command',
      })
      continue
    }

    if (kind === 'file_change') {
      const path = asString(payload.path) || asString(payload.file_path) || toolName
      rows.push({
        key: `diff:${asString(event.id)}`,
        kind: 'diff',
        at,
        diff: {
          path,
          patch: displayValue(payload.patch, 20_000),
          status,
          added: asNumber(payload.added),
          removed: asNumber(payload.removed),
        },
      })
      continue
    }

    if (kind === 'test_result') {
      const summary =
        asString(payload.summary) ||
        asString(payload.message) ||
        asString(payload.command) ||
        toolName ||
        'test'
      rows.push({
        key: `test:${asString(event.id)}`,
        kind: 'test',
        at,
        test: {
          summary,
          passed: asNumber(payload.passed),
          failed: asNumber(payload.failed),
          exitCode: asNumber(payload.exit_code),
          status,
        },
      })
    }
  }

  // Derived `command` events duplicate the run_command tool card; only render
  // the ones that have no matching tool card (older recordings).
  const toolCards = [...tools.values()]
  for (const command of commands) {
    const commandText = asString(command.payload.command)
    const duplicate = toolCards.some(
      (card) =>
        card.data.name === 'run_command' &&
        commandText.length > 0 &&
        card.data.args.includes(commandText),
    )
    if (duplicate) continue
    const stdout = asString(command.payload.stdout)
    const stderr = asString(command.payload.stderr)
    rows.push({
      key: `cmd:${command.id}`,
      kind: 'tool',
      at: command.at,
      tool: {
        callId: `cmd:${command.id}`,
        name: command.name,
        status: command.status || 'completed',
        args: commandText,
        result: displayValue(stdout || stderr),
        exitCode: asNumber(command.payload.exit_code),
      },
    })
  }

  for (const card of toolCards) {
    rows.push({ key: `tool:${card.data.callId}`, kind: 'tool', at: card.at, tool: card.data })
  }

  // In-flight tool calls from the WS overlay cover the gap before the
  // execution event is persisted.
  if (live?.running) {
    for (const tool of live.tools) {
      if (!tool.callId || tools.has(tool.callId)) continue
      rows.push({
        key: `tool:${tool.callId}`,
        kind: 'tool',
        at: now,
        tool: {
          callId: tool.callId,
          name: tool.name,
          status: tool.status || 'running',
          args: displayValue(tool.args),
          result: displayValue(tool.resultText ?? tool.stdout),
          durationMs: tool.durationMs ?? null,
          error: tool.error ?? null,
        },
      })
    }
  }

  rows.sort((a, b) => {
    const left = Date.parse(a.at)
    const right = Date.parse(b.at)
    const safeLeft = Number.isNaN(left) ? Number.MAX_SAFE_INTEGER : left
    const safeRight = Number.isNaN(right) ? Number.MAX_SAFE_INTEGER : right
    return safeLeft - safeRight
  })

  const liveText = (live?.text ?? '').trim()
  const persistedAgentText = new Set(
    messages
      .filter((message) => message.sender_type !== 'user')
      .map((message) => (message.content ?? '').trim())
      .filter(Boolean),
  )
  const showLiveText = Boolean(liveText) && !persistedAgentText.has(liveText)
  if (live && (live.running || showLiveText)) {
    rows.push({
      key: `live:${live.turnId ?? 'turn'}`,
      kind: 'message',
      at: now,
      message: {
        live: true,
        content: live.text,
        isUser: false,
        status: live.running ? 'processing' : live.status,
        running: live.running,
        createdAt: live.startedAt ? new Date(live.startedAt).toISOString() : now,
        turnId: live.turnId,
      },
    })
  }

  return rows
}

const STATUS_LABELS: Record<string, string> = {
  created: 'message.status.created',
  delivered: 'message.status.delivered',
  acknowledged: 'message.status.acknowledged',
  processing: 'message.status.processing',
  completed: 'message.status.completed',
  failed: 'message.status.failed',
  cancelled: 'message.status.cancelled',
  retrying: 'message.status.retrying',
  unknown: 'message.status.unknown',
}

export function messageStatusKey(status?: string | null): string {
  return STATUS_LABELS[(status ?? '').toLowerCase()] ?? 'message.status.unknown'
}

export function messageStatusTone(status?: string | null): Tone {
  switch ((status ?? '').toLowerCase()) {
    case 'processing':
    case 'running':
      return 'accent'
    case 'completed':
      return 'success'
    case 'delivered':
    case 'acknowledged':
      return 'info'
    case 'failed':
    case 'error':
      return 'danger'
    case 'retrying':
      return 'warning'
    default:
      return 'neutral'
  }
}

export function toolStatusTone(status?: string | null): Tone {
  switch ((status ?? '').toLowerCase()) {
    case 'running':
    case 'pending':
      return 'accent'
    case 'completed':
    case 'success':
      return 'success'
    case 'failed':
    case 'error':
      return 'danger'
    case 'cancelled':
      return 'danger'
    default:
      return 'neutral'
  }
}

export function deliveryStatusKey(status?: string | null): string {
  return STATUS_LABELS[(status ?? '').toLowerCase()] ?? 'message.status.unknown'
}
