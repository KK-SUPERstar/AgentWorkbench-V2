import type { ReactNode } from 'react'
import { cn } from '../../lib/utils'

export function EmptyState({
  icon,
  title,
  hint,
  action,
  className,
  compact = false,
}: {
  icon?: ReactNode
  title: ReactNode
  hint?: ReactNode
  action?: ReactNode
  className?: string
  compact?: boolean
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center gap-2 text-center',
        compact ? 'px-4 py-6' : 'px-6 py-14',
        className,
      )}
    >
      {icon ? (
        <div className="mb-1 flex size-11 items-center justify-center rounded-xl border border-border bg-surface-2 text-fg-subtle [&_svg]:size-5">
          {icon}
        </div>
      ) : null}
      <div className="text-[var(--font-size-md)] font-medium text-fg">{title}</div>
      {hint ? <div className="max-w-[360px] text-[var(--font-size-sm)] leading-relaxed text-fg-muted">{hint}</div> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  )
}
