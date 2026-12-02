import { afterEach, describe, expect, it, vi } from 'vitest'
import { BackendHealthWatch, type BackendStatus } from './connection'

function createWatch(options: {
  probe: () => Promise<{ status: string }>
  onStatusChange?: (status: BackendStatus) => void
  onRecovered?: () => void
  intervalMs?: number
  failureThreshold?: number
}) {
  const watch = new BackendHealthWatch({
    onStatusChange: options.onStatusChange ?? (() => {}),
    onRecovered: options.onRecovered ?? (() => {}),
    probe: options.probe,
    intervalMs: options.intervalMs ?? 100,
    failureThreshold: options.failureThreshold ?? 3,
  })
  return watch
}

describe('BackendHealthWatch', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('starts as starting and turns online on a ready probe', async () => {
    vi.useFakeTimers()
    const statuses: BackendStatus[] = []
    const watch = createWatch({
      probe: async () => ({ status: 'ready' }),
      onStatusChange: (status) => statuses.push(status),
    })
    watch.start()
    expect(watch.getStatus()).toBe('starting')
    await vi.advanceTimersToNextTimerAsync()
    expect(statuses).toEqual(['online'])
    expect(watch.getStatus()).toBe('online')
  })

  it('keeps starting while the backend reports booting', async () => {
    vi.useFakeTimers()
    const watch = createWatch({ probe: async () => ({ status: 'starting' }) })
    watch.start()
    await vi.advanceTimersToNextTimerAsync()
    expect(watch.getStatus()).toBe('starting')
  })

  it('goes offline after the failure threshold and recovers once', async () => {
    vi.useFakeTimers()
    let failing = true
    const statuses: BackendStatus[] = []
    let recovered = 0
    const watch = createWatch({
      probe: async () => {
        if (failing) throw new Error('network down')
        return { status: 'ready' }
      },
      onStatusChange: (status) => statuses.push(status),
      onRecovered: () => {
        recovered += 1
      },
    })
    watch.start()
    // 阈值 3：连续多次探测失败后进入 offline（具体步数取决于微任务刷新时机）。
    for (let i = 0; i < 6 && watch.getStatus() !== 'offline'; i += 1) {
      await vi.advanceTimersToNextTimerAsync()
    }
    expect(statuses).toEqual(['offline'])
    expect(watch.getStatus()).toBe('offline')
    // 恢复：一次成功即回 online，并触发一次恢复回调（WS 重连）。
    failing = false
    await vi.advanceTimersToNextTimerAsync()
    expect(statuses).toEqual(['offline', 'online'])
    expect(recovered).toBe(1)
  })

  it('stops polling after stop()', async () => {
    vi.useFakeTimers()
    let calls = 0
    const watch = createWatch({
      probe: async () => {
        calls += 1
        return { status: 'ready' }
      },
    })
    watch.start()
    await vi.advanceTimersToNextTimerAsync()
    const callsAfterFirst = calls
    watch.stop()
    await vi.advanceTimersToNextTimerAsync()
    await vi.advanceTimersToNextTimerAsync()
    expect(callsAfterFirst).toBeGreaterThan(0)
    expect(calls).toBe(callsAfterFirst)
  })

  it('ignores probe results that arrive after stop()', async () => {
    vi.useFakeTimers()
    let resolveProbe: (value: { status: string }) => void = () => {}
    const watch = createWatch({
      probe: () => new Promise((resolve) => {
        resolveProbe = resolve
      }),
    })
    watch.start()
    watch.stop()
    resolveProbe({ status: 'ready' })
    await Promise.resolve()
    expect(watch.getStatus()).toBe('starting')
  })
})
