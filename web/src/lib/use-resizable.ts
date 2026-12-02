import { useCallback, type PointerEvent as ReactPointerEvent } from 'react'
import { clamp } from './utils'

/** Pointer-drag resize helper for side panels. */
export function useDragWidth(options: {
  value: number
  min: number
  max: number
  onChange: (next: number) => void
  /** ``left`` for a panel whose handle sits on its left edge (growth is leftward). */
  direction?: 'left' | 'right'
}) {
  const { value, min, max, onChange, direction = 'right' } = options
  return useCallback(
    (event: ReactPointerEvent<HTMLElement>) => {
      if (event.button !== 0) return
      event.preventDefault()
      const startX = event.clientX
      const startValue = value
      const target = event.currentTarget
      target.setPointerCapture?.(event.pointerId)
      const previousCursor = document.body.style.cursor
      const previousUserSelect = document.body.style.userSelect
      document.body.style.cursor = 'col-resize'
      document.body.style.userSelect = 'none'

      const move = (moveEvent: PointerEvent) => {
        const delta = direction === 'left' ? startX - moveEvent.clientX : moveEvent.clientX - startX
        onChange(clamp(startValue + delta, min, max))
      }
      const up = () => {
        window.removeEventListener('pointermove', move)
        window.removeEventListener('pointerup', up)
        window.removeEventListener('pointercancel', up)
        document.body.style.cursor = previousCursor
        document.body.style.userSelect = previousUserSelect
      }
      window.addEventListener('pointermove', move)
      window.addEventListener('pointerup', up)
      window.addEventListener('pointercancel', up)
    },
    [value, min, max, onChange, direction],
  )
}
