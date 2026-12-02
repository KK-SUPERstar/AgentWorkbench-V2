import type { HTMLAttributes, ReactNode } from 'react'
import { cn } from '../../lib/utils'

export function PageHeader({
  title,
  description,
  actions,
  className,
  children,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  className?: string
  children?: ReactNode
}) {
  return (
    <header
      className={cn(
        'flex flex-wrap items-start justify-between gap-3 border-b border-border px-[var(--page-pad)] py-4',
        className,
      )}
    >
      <div className="min-w-0">
        <h1 className="truncate text-[var(--font-size-2xl)] font-semibold tracking-[-0.01em] text-fg">
          {title}
        </h1>
        {description ? (
          <p className="mt-0.5 text-[var(--font-size-sm)] leading-relaxed text-fg-muted">{description}</p>
        ) : null}
        {children}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </header>
  )
}

export function Panel({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLDivElement> & { children?: ReactNode }) {
  return (
    <div className={cn('panel', className)} {...props}>
      {children}
    </div>
  )
}

export function SectionTitle({
  children,
  hint,
  actions,
  className,
}: {
  children: ReactNode
  hint?: ReactNode
  actions?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex items-center justify-between gap-3', className)}>
      <div className="flex min-w-0 items-baseline gap-2">
        <h2 className="truncate text-[var(--font-size-md)] font-semibold text-fg">{children}</h2>
        {hint ? <span className="truncate text-[var(--font-size-xs)] text-fg-subtle">{hint}</span> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-1.5">{actions}</div> : null}
    </div>
  )
}

export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd
      className={cn(
        'rounded border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] font-medium text-fg-subtle',
        className,
      )}
    >
      {children}
    </kbd>
  )
}
