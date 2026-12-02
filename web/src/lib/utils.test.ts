import { describe, expect, it } from 'vitest'
import {
  clamp,
  formatDuration,
  formatNumber,
  isRunningStatus,
  needsAttention,
  shortId,
} from './utils'

describe('utils', () => {
  it('clamps into range', () => {
    expect(clamp(5, 1, 3)).toBe(3)
    expect(clamp(0, 1, 3)).toBe(1)
    expect(clamp(2, 1, 3)).toBe(2)
  })

  it('formats durations with sensible units', () => {
    expect(formatDuration(12)).toBe('12ms')
    expect(formatDuration(1500)).toBe('1.50s')
    expect(formatDuration(65_000)).toBe('1m 5s')
    expect(formatDuration(null)).toBe('—')
  })

  it('formats large numbers compactly', () => {
    expect(formatNumber(999)).toBe('999')
    expect(formatNumber(1500)).toBe('1.5k')
    expect(formatNumber(2_500_000)).toBe('2.50M')
  })

  it('classifies session states', () => {
    expect(isRunningStatus('running')).toBe(true)
    expect(isRunningStatus('tool')).toBe(true)
    expect(isRunningStatus('idle')).toBe(false)
    expect(needsAttention('failed')).toBe(true)
    expect(needsAttention('paused')).toBe(true)
  })

  it('shortens long ids only', () => {
    expect(shortId('sess_1234567890')).toContain('…')
    expect(shortId('abc')).toBe('abc')
    expect(shortId(null)).toBe('—')
  })
})
