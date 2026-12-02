import { forwardRef, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

const fieldClasses = [
  'w-full rounded-lg border border-border bg-surface-2 text-fg',
  'placeholder:text-fg-subtle',
  'transition-colors duration-150',
  'hover:border-border-strong',
  'focus:border-[var(--border-focus)] focus:outline-none focus:ring-1 focus:ring-[var(--border-focus)]/40',
  'disabled:cursor-not-allowed disabled:opacity-55',
].join(' ')

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return (
      <input
        ref={ref}
        className={cn(
          fieldClasses,
          'h-[var(--control-h)] px-3 text-[var(--font-size-base)]',
          className,
        )}
        {...props}
      />
    )
  },
)

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...props }, ref) {
    return (
      <textarea
        ref={ref}
        className={cn(
          fieldClasses,
          'min-h-[76px] resize-y px-3 py-2 text-[var(--font-size-base)] leading-relaxed',
          className,
        )}
        {...props}
      />
    )
  },
)

export function FieldLabel({
  htmlFor,
  children,
  hint,
  required,
  className,
}: {
  htmlFor?: string
  children: ReactNode
  hint?: ReactNode
  required?: boolean
  className?: string
}) {
  return (
    <label
      htmlFor={htmlFor}
      className={cn('flex items-baseline justify-between gap-3 text-[var(--font-size-sm)]', className)}
    >
      <span className="font-medium text-fg">{children}</span>
      {hint ? <span className="text-xs text-fg-subtle">{hint}</span> : null}
      {required ? <span className="text-xs text-danger">*</span> : null}
    </label>
  )
}

export function Field({
  label,
  hint,
  required,
  htmlFor,
  children,
  className,
}: {
  label?: ReactNode
  hint?: ReactNode
  required?: boolean
  htmlFor?: string
  children: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      {label ? (
        <FieldLabel htmlFor={htmlFor} hint={hint} required={required}>
          {label}
        </FieldLabel>
      ) : null}
      {children}
    </div>
  )
}
