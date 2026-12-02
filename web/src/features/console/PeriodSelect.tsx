import { useT } from '../../lib/i18n'
import { cn } from '../../lib/utils'

export type PeriodPreset = 'today' | '7d' | '30d' | '90d' | 'custom'

export interface PeriodRange {
  from: string | null
  to: string | null
}

export function periodRangeFor(preset: PeriodPreset, custom?: { from?: string; to?: string }): PeriodRange {
  const now = new Date()
  const to = now.toISOString()
  switch (preset) {
    case 'today': {
      const start = new Date(now.getFullYear(), now.getMonth(), now.getDate())
      return { from: start.toISOString(), to }
    }
    case '7d': {
      const start = new Date(now.getTime() - 7 * 24 * 3600 * 1000)
      return { from: start.toISOString(), to }
    }
    case '30d': {
      const start = new Date(now.getTime() - 30 * 24 * 3600 * 1000)
      return { from: start.toISOString(), to }
    }
    case '90d': {
      const start = new Date(now.getTime() - 90 * 24 * 3600 * 1000)
      return { from: start.toISOString(), to }
    }
    case 'custom':
      return {
        from: custom?.from ? new Date(custom.from).toISOString() : null,
        to: custom?.to ? new Date(custom.to).toISOString() : null,
      }
    default:
      return { from: null, to: null }
  }
}

const PRESETS: Array<{ value: PeriodPreset; labelKey: string }> = [
  { value: 'today', labelKey: 'console.period.today' },
  { value: '7d', labelKey: 'console.period.days7' },
  { value: '30d', labelKey: 'console.period.days30' },
  { value: '90d', labelKey: 'console.period.days90' },
  { value: 'custom', labelKey: 'console.period.custom' },
]

export function PeriodSelect({
  value,
  onChange,
  customFrom,
  customTo,
  onCustomFromChange,
  onCustomToChange,
}: {
  value: PeriodPreset
  onChange: (preset: PeriodPreset) => void
  customFrom: string
  customTo: string
  onCustomFromChange: (value: string) => void
  onCustomToChange: (value: string) => void
}) {
  const t = useT()

  return (
    <div className="flex items-center gap-1.5">
      <div className="flex rounded-lg border border-border bg-surface-1 p-0.5" role="group" aria-label={t('console.period.label')}>
        {PRESETS.map((preset) => (
          <button
            key={preset.value}
            type="button"
            onClick={() => onChange(preset.value)}
            className={cn(
              'rounded-md px-2 py-1 text-[11px] font-medium transition-colors',
              value === preset.value
                ? 'bg-surface-3 text-fg'
                : 'text-fg-muted hover:text-fg',
            )}
            aria-pressed={value === preset.value}
          >
            {t(preset.labelKey)}
          </button>
        ))}
      </div>
      {value === 'custom' ? (
        <div className="flex items-center gap-1">
          <input
            type="date"
            value={customFrom}
            onChange={(event) => onCustomFromChange(event.target.value)}
            className="h-8 rounded-lg border border-border bg-surface-1 px-2 text-[11px] text-fg outline-none focus:border-border-strong"
            aria-label={t('console.period.from')}
          />
          <span className="text-[11px] text-fg-subtle">~</span>
          <input
            type="date"
            value={customTo}
            onChange={(event) => onCustomToChange(event.target.value)}
            className="h-8 rounded-lg border border-border bg-surface-1 px-2 text-[11px] text-fg outline-none focus:border-border-strong"
            aria-label={t('console.period.to')}
          />
        </div>
      ) : null}
    </div>
  )
}