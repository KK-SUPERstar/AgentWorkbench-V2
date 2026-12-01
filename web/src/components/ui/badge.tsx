import { cva, type VariantProps } from 'class-variance-authority'
import type { HTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-medium leading-4 tracking-wide',
  {
    variants: {
      variant: {
        neutral: 'border-border bg-surface-3 text-fg-muted',
        accent: 'border-[var(--accent-border)] bg-accent-dim text-accent',
        success: 'border-transparent bg-success-dim text-success',
        warning: 'border-transparent bg-warning-dim text-warning',
        danger: 'border-transparent bg-danger-dim text-danger',
        info: 'border-transparent bg-info-dim text-info',
        outline: 'border-border bg-transparent text-fg-subtle',
      },
    },
    defaultVariants: { variant: 'neutral' },
  },
)

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}

export type Tone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info'

export function toneForStatus(status: string | undefined): Tone {
  switch ((status ?? '').toLowerCase()) {
    case 'running':
    case 'tool':
    case 'connecting':
      return 'accent'
    case 'completed':
    case 'success':
    case 'ready':
    case 'idle':
      return 'success'
    case 'queued':
    case 'paused':
    case 'pending':
    case 'waiting':
      return 'warning'
    case 'failed':
    case 'error':
    case 'cancelled':
    case 'interrupted':
    case 'denied':
      return 'danger'
    default:
      return 'neutral'
  }
}
