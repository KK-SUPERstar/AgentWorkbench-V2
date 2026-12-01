import { useDragWidth } from '../../lib/use-resizable'
import { clamp, cn } from '../../lib/utils'

/**
 * Draggable panel edge. Keyboard arrows move the separator itself, so the
 * sidebar grows with ArrowRight and the right-hand inspector with ArrowLeft.
 */
export function ResizeHandle({
  edge,
  label,
  value,
  min,
  max,
  onChange,
  className,
}: {
  edge: 'left' | 'right'
  label: string
  value: number
  min: number
  max: number
  onChange: (next: number) => void
  className?: string
}) {
  const startDrag = useDragWidth({
    value,
    min,
    max,
    onChange,
    direction: edge === 'left' ? 'left' : 'right',
  })

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={Math.round(value)}
      tabIndex={0}
      onPointerDown={startDrag}
      onKeyDown={(event) => {
        const delta =
          event.key === 'ArrowLeft' ? -16 : event.key === 'ArrowRight' ? 16 : 0
        if (!delta) return
        event.preventDefault()
        const outward = edge === 'left' ? -delta : delta
        onChange(clamp(value + outward, min, max))
      }}
      className={cn(
        'absolute top-0 z-20 h-full w-[7px] cursor-col-resize outline-none transition-colors',
        'hover:bg-accent/25 focus-visible:bg-accent/40',
        edge === 'left' ? '-left-[3px]' : '-right-[3px]',
        className,
      )}
    />
  )
}
