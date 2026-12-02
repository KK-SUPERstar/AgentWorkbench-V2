import { describe, expect, it } from 'vitest'
import type { Task } from '../../api/types'
import {
  effectLine,
  formatNumber,
  hasBudgetLimits,
  isSettledEffect,
  ratio,
  riskyEffectCount,
  taskPercent,
  taskStatusTone,
} from './task-utils'

const task = (budget: Record<string, unknown> | undefined, progress: Record<string, unknown> = {}): Task => ({
  id: 't1',
  title: 'Task',
  status: 'running',
  budget,
  progress,
})

describe('task budget classification', () => {
  it('treats only token/step caps as execution budgets', () => {
    expect(hasBudgetLimits(task({ max_deliveries: 20 }))).toBe(false)
    expect(hasBudgetLimits(task({ max_tokens: 1000 }))).toBe(true)
    expect(hasBudgetLimits(task({ max_wall_seconds: 60, max_model_calls: 3 }))).toBe(true)
    expect(hasBudgetLimits(task(undefined))).toBe(false)
  })
})

describe('task metrics', () => {
  it('clamps ratios and formats numbers', () => {
    expect(ratio(50, 100)).toBe(0.5)
    expect(ratio(250, 100)).toBe(1)
    expect(ratio(10, 0)).toBe(0)
    expect(ratio(undefined, 100)).toBe(0)
    expect(formatNumber(1200)).toBe('1200')
    expect(formatNumber(12.5)).toBe('12.50')
    expect(formatNumber(null)).toBe('0')
  })

  it('derives display percent from progress', () => {
    expect(taskPercent(task(undefined, { percent: 42 }))).toBe(42)
    expect(taskPercent(task(undefined, { percent: 250 }))).toBe(100)
    expect(taskPercent(task(undefined, { percent: -5 }))).toBe(0)
    expect(taskPercent(task(undefined))).toBe(0)
  })

  it('maps task statuses to badge tones', () => {
    expect(taskStatusTone('running')).toBe('accent')
    expect(taskStatusTone('paused')).toBe('warning')
    expect(taskStatusTone('completed')).toBe('success')
    expect(taskStatusTone('cancelled')).toBe('danger')
    expect(taskStatusTone('failed')).toBe('danger')
    expect(taskStatusTone('queued')).toBe('neutral')
  })
})

describe('effect settlement', () => {
  it('knows which effect states are settled', () => {
    expect(isSettledEffect('completed')).toBe(true)
    expect(isSettledEffect('failed')).toBe(true)
    expect(isSettledEffect('denied')).toBe(true)
    expect(isSettledEffect('discarded')).toBe(true)
    expect(isSettledEffect('uncertain')).toBe(false)
    expect(isSettledEffect(undefined)).toBe(false)
  })

  it('counts unfinished effects and renders their line', () => {
    const effects = [
      { tool_name: 'write_file', status: 'completed', policy: 'local_cache' },
      { tool_name: 'run_command', status: 'uncertain', policy: 'uncertain_only' },
    ]
    expect(riskyEffectCount(effects)).toBe(1)
    expect(effectLine(effects[1])).toBe('run_command · uncertain · uncertain_only')
    expect(effectLine({})).toBe('? · ? · ?')
  })
})
