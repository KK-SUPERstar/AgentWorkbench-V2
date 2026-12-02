import { useEffect } from 'react'
import { api } from '../api/endpoints'
import type { BackendStatus } from '../api/types'
import { useAppStore } from '../stores/app'

export type { BackendStatus }

export interface BackendHealthProbe {
  status: string
  version?: string
}

const DEFAULT_INTERVAL_MS = 5_000
const DEFAULT_FAILURE_THRESHOLD = 3

/**
 * Backend service watchdog.
 *
 * The backend is an independent process: the browser only connects to it.
 * Refreshing, closing the tab or losing the network must never stop an agent —
 * this watchdog only observes service reachability and drives the UI banner.
 *
 * - polls `/system/health` (Bearer token from the page bootstrap)
 * - `starting` → backend booting; `online` → reachable; `offline` →
 *   `failureThreshold` consecutive probe failures (network loss or the
 *   service really stopped)
 * - on recovery it fires `onRecovered` so the WS layer can reconnect at once
 *   instead of waiting out its backoff window
 */
export class BackendHealthWatch {
  private status: BackendStatus = 'starting'
  private failures = 0
  private timer: ReturnType<typeof setInterval> | null = null
  private stopped = false
  private onStatusChange: (status: BackendStatus) => void
  private onRecovered: () => void

  private probe: () => Promise<BackendHealthProbe>
  private intervalMs: number
  private failureThreshold: number

  constructor(options: {
    onStatusChange: (status: BackendStatus) => void
    onRecovered: () => void
    probe?: () => Promise<BackendHealthProbe>
    intervalMs?: number
    failureThreshold?: number
  }) {
    this.onStatusChange = options.onStatusChange
    this.onRecovered = options.onRecovered
    this.probe = options.probe ?? (() => api.health())
    this.intervalMs = options.intervalMs ?? DEFAULT_INTERVAL_MS
    this.failureThreshold = options.failureThreshold ?? DEFAULT_FAILURE_THRESHOLD
  }


  start() {
    if (this.stopped || this.timer) return
    this.stopped = false
    void this.check()
    this.timer = setInterval(() => void this.check(), this.intervalMs)
  }

  stop() {
    this.stopped = true
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  getStatus(): BackendStatus {
    return this.status
  }

  private async check() {
    if (this.stopped) return
    try {
      const info = await this.probe()
      if (this.stopped) return
      this.failures = 0
      const next: BackendStatus = info.status === 'starting' ? 'starting' : 'online'
      this.setStatus(next)
    } catch {
      if (this.stopped) return
      this.failures += 1
      if (this.failures >= this.failureThreshold) this.setStatus('offline')
    }
  }

  private setStatus(next: BackendStatus) {
    if (this.status === next) return
    const wasOffline = this.status === 'offline'
    this.status = next
    this.onStatusChange(next)
    if (wasOffline && next !== 'offline') this.onRecovered()
  }
}

/**
 * App-level hook: one watchdog per document; the store keeps the latest
 * status so every shell surface reads the same truth. Latency/version stay
 * in the existing `backend` slice for the status bar.
 */
export function useBackendConnection(onRecovered: () => void) {
  const setBackendStatus = useAppStore((state) => state.setBackendStatus)
  const setBackend = useAppStore((state) => state.setBackend)
  useEffect(() => {
    const watch = new BackendHealthWatch({
      onStatusChange: (status) => {
        setBackendStatus(status)
        setBackend({ healthy: status !== 'offline' })
      },
      onRecovered,
    })
    watch.start()
    return () => watch.stop()
  }, [setBackendStatus, setBackend, onRecovered])
}
