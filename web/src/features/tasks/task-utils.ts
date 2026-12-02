import type { Task } from '../../api/types'

export const BUDGET_KEYS = [
  'max_tokens',
  'max_model_calls',
  'max_tool_calls',
  'max_wall_seconds',
] as const

/** Collaboration tasks carry `{max_deliveries}` only; those are delivery caps,
 * not execution budgets, and must not make a task look budgeted. */
export function hasBudgetLimits(task: Task): boolean {
  return BUDGET_KEYS.some((key) => Boolean(task.budget?.[key]))
}

export function ratio(observed: unknown, limit: unknown): number {
  const o = typeof observed === 'number' ? observed : Number(observed) || 0
  const l = typeof limit === 'number' ? limit : Number(limit) || 0
  if (!Number.isFinite(o) || !Number.isFinite(l) || l <= 0) return 0
  return Math.min(o / l, 1)
}

export function formatNumber(value: unknown): string {
  const num = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(num)) return '0'
  return Number.isInteger(num) ? String(num) : num.toFixed(2)
}

export function taskPercent(task: Task): number {
  const raw = task.progress?.percent
  const num = typeof raw === 'number' ? raw : Number(raw)
  return Number.isFinite(num) ? Math.max(0, Math.min(100, Math.round(num))) : 0
}

export function taskStatusTone(status: string): 'accent' | 'warning' | 'danger' | 'success' | 'neutral' {
  switch (status) {
    case 'running':
      return 'accent'
    case 'paused':
      return 'warning'
    case 'completed':
      return 'success'
    case 'cancelled':
    case 'failed':
      return 'danger'
    default:
      return 'neutral'
  }
}

/** Only these effect states are settled; anything else needs a human check. */
export const SETTLED_EFFECT_STATES = ['completed', 'failed', 'denied', 'discarded'] as const

export function isSettledEffect(status: unknown): boolean {
  return (SETTLED_EFFECT_STATES as readonly string[]).includes(String(status))
}

export function riskyEffectCount(effects: Array<Record<string, unknown>>): number {
  return effects.filter((effect) => !isSettledEffect(effect.status)).length
}

export function effectLine(effect: Record<string, unknown>): string {
  const tool = String(effect.tool_name ?? '?')
  const status = String(effect.status ?? '?')
  const policy = String(effect.policy ?? '?')
  const error = effect.error ? ` · ${String(effect.error)}` : ''
  return `${tool} · ${status} · ${policy}${error}`
}
