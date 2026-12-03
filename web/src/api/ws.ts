import type { ConnectionState, RuntimeEvent } from './types'
import { wsUrl } from './client'

type EventHandler = (event: RuntimeEvent) => void
type StateHandler = (state: ConnectionState, attempt: number, reason?: string) => void

const BACKOFF_MS = [500, 1000, 2000, 4000, 8000]
const WATCHDOG_MS = 40_000
const DEDUP_LIMIT = 2000

/**
 * WebSocket client for /events.
 * - exponential backoff reconnect (0.5s → 8s)
 * - ping/pong heartbeat (server pings every 15s; we answer pong)
 * - event_id de-duplication
 * - sequence regression detection → one resync callback
 * - reconnects are state changes only; execution continues server-side.
 */
export class WsClient {
  private socket: WebSocket | null = null
  private closed = false
  private attempt = 0
  private retryTimer: ReturnType<typeof setTimeout> | null = null
  private watchdogTimer: ReturnType<typeof setInterval> | null = null
  private lastMessageAt = 0
  private lastSeq = 0
  private seen = new Set<string>()
  private seenOrder: string[] = []
  private resyncing = false
  private sessionFilter: string | null = null
  private state: ConnectionState = 'disconnected'
  private hadConnection = false

  onEvent: EventHandler
  onState: StateHandler
  onResync: (reason: string) => void

  constructor(handlers: {
    onEvent: EventHandler
    onState: StateHandler
    onResync: (reason: string) => void
  }) {
    this.onEvent = handlers.onEvent
    this.onState = handlers.onState
    this.onResync = handlers.onResync
  }

  connect(sessionId?: string | null) {
    if (sessionId !== undefined) this.sessionFilter = sessionId
    if (this.closed) return
    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return
    }
    this.clearTimers()
    this.setState('connecting')
    const url = wsUrl() + (this.sessionFilter ? `&session_id=${encodeURIComponent(this.sessionFilter)}` : '')
    let socket: WebSocket
    try {
      socket = new WebSocket(url)
    } catch (error) {
      this.scheduleReconnect(`connect: ${String(error)}`)
      return
    }
    this.socket = socket
    socket.onopen = () => {
      this.attempt = 0
      this.lastMessageAt = Date.now()
      this.setState('connected')
      this.startWatchdog()
      if (this.hadConnection) {
        // Events are not replayed; ask the shell to refetch every snapshot.
        this.onResync('reconnected')
      }
      this.hadConnection = true
    }
    socket.onmessage = (message) => this.onMessage(message.data)
    socket.onerror = () => {
      this.scheduleReconnect('socket_error')
    }
    socket.onclose = (event) => {
      if (event.code === 4401) {
        this.setState('disconnected', 'unauthorized')
        return
      }
      this.scheduleReconnect(`closed:${event.code}`)
    }
  }

  private onMessage(raw: unknown) {
    this.lastMessageAt = Date.now()
    if (typeof raw !== 'string') return
    let decoded: RuntimeEvent
    try {
      decoded = JSON.parse(raw) as RuntimeEvent
    } catch {
      return
    }
    if (decoded.type === 'ping') {
      this.send({ type: 'pong' })
      return
    }
    // A09：服务端因队列溢出丢帧时显式要求补快照。连接本身仍然正常，
    // 只靠序号倒退无法发现这种陈旧状态。
    if ((decoded as { type?: string }).type === 'resync_required') {
      const reason = (decoded as { reason?: string }).reason ?? 'server_dropped'
      if (!this.resyncing) {
        this.resyncing = true
        this.onResync(reason)
        setTimeout(() => {
          this.resyncing = false
        }, 3000)
      }
      return
    }
    if (decoded.type !== 'event') return
    if (decoded.event_id) {
      if (this.seen.has(decoded.event_id)) return
      this.seen.add(decoded.event_id)
      this.seenOrder.push(decoded.event_id)
      if (this.seenOrder.length > DEDUP_LIMIT) {
        const oldest = this.seenOrder.shift()
        if (oldest) this.seen.delete(oldest)
      }
    }
    if (typeof decoded.seq === 'number' && decoded.seq > 0) {
      if (this.lastSeq > 0 && decoded.seq < this.lastSeq && !this.resyncing) {
        this.resyncing = true
        this.onResync('sequence_regression')
        setTimeout(() => {
          this.resyncing = false
        }, 3000)
      }
      this.lastSeq = Math.max(this.lastSeq, decoded.seq)
    }
    this.onEvent(decoded)
  }

  private startWatchdog() {
    this.watchdogTimer = setInterval(() => {
      if (Date.now() - this.lastMessageAt > WATCHDOG_MS) {
        this.scheduleReconnect('silence')
      }
    }, 10_000)
  }

  private scheduleReconnect(reason: string) {
    if (this.closed) return
    this.clearTimers()
    try {
      this.socket?.close()
    } catch {
      // ignore
    }
    this.socket = null
    // 首次失败后进入退避窗口：UI 应显示「重连中」而不是「已断开」。
    this.setState(this.attempt > 0 ? 'reconnecting' : 'disconnected', reason)
    const delay = BACKOFF_MS[Math.min(this.attempt, BACKOFF_MS.length - 1)]
    this.attempt += 1
    this.retryTimer = setTimeout(() => this.connect(), delay)
  }

  private clearTimers() {
    if (this.retryTimer) clearTimeout(this.retryTimer)
    if (this.watchdogTimer) clearInterval(this.watchdogTimer)
    this.retryTimer = null
    this.watchdogTimer = null
  }

  send(payload: unknown) {
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(JSON.stringify(payload))
    }
  }

  subscribe(sessionId: string | null) {
    this.sessionFilter = sessionId
    this.send({ type: 'subscribe', session_id: sessionId })
  }

  private setState(next: ConnectionState, reason?: string) {
    if (this.state === next && next !== 'disconnected') return
    this.state = next
    this.onState(next, this.attempt, reason)
  }

  close() {
    this.closed = true
    this.clearTimers()
    try {
      this.socket?.close()
    } catch {
      // ignore
    }
    this.socket = null
    this.setState('disconnected', 'client_closed')
  }
}
