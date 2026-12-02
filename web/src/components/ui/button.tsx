import { Slot } from '@radix-ui/react-slot'
import { cva, type VariantProps } from 'class-variance-authority'
import { forwardRef, type ButtonHTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

export const buttonVariants = cva(
  [
    'inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-lg',
    'font-medium transition-[background-color,color,border-color,box-shadow] duration-150',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--canvas)]',
    'disabled:pointer-events-none',
    '[&_svg]:size-4 [&_svg]:shrink-0',
  ].join(' '),
  {
    variants: {
      variant: {
        default: 'bg-accent text-accent-ink hover:bg-accent-strong disabled:bg-[#2A2F38] disabled:text-[#C4CBD6]',
        secondary:
          'border border-border bg-surface-3 text-fg hover:border-border-strong hover:bg-surface-4 disabled:opacity-45',
        outline:
          'border border-border bg-transparent text-fg hover:border-border-strong hover:bg-surface-2 disabled:opacity-45',
        ghost: 'bg-transparent text-fg-muted hover:bg-surface-2 hover:text-fg disabled:opacity-45',
        soft: 'bg-accent-dim text-accent hover:bg-[var(--accent-border)]/20 disabled:opacity-45',
        danger: 'bg-danger text-[#1a0500] hover:brightness-110 disabled:opacity-45',
        'danger-ghost': 'bg-transparent text-danger hover:bg-danger-dim disabled:opacity-45',
        link: 'h-auto bg-transparent p-0 text-accent underline-offset-4 hover:underline',
      },
      size: {
        sm: 'h-8 px-3 text-[var(--font-size-sm)]',
        md: 'h-[var(--control-h)] px-4 text-[var(--font-size-base)]',
        lg: 'h-10 px-5 text-[var(--font-size-md)]',
        icon: 'size-[var(--control-h)] p-0',
        'icon-sm': 'size-8 p-0',
        'icon-xs': 'size-6 p-0 [&_svg]:size-3.5',
      },
    },
    defaultVariants: { variant: 'default', size: 'md' },
  },
)

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, asChild = false, type = 'button', ...props },
  ref,
) {
  const Component = asChild ? Slot : 'button'
  return (
    <Component
      ref={ref}
      type={asChild ? undefined : type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  )
})
